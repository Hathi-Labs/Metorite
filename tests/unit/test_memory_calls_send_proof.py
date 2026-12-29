"""The memory calls name the member of the run, with a proof. PLN-6c, task 6801.

Spec: ``seat_plans.md`` §4 rule 9 and §11.1.

Mem0, Graphiti and the capability index called the AI with the key of the box
and no member. A seat allowance draws on a proven member only, so such a call
would be free for the member and unbilled for the seat. Each path now takes the
member and the proof from the RUN CONTEXT, for each request:

* the chat model of Mem0 through ``attributed_openai_sync``;
* the embeddings of Mem0 and Graphiti through ``acb_llm.routed.embed_on_router``;
* the capability index through ``gateway.kb_index.embed.embed``.

🔴 **One Mem0 client serves the whole process.** So the tests here use ONE
client for two members, in turn and at the same time. A member on the client
would name the first person for everybody.

The tests run the real Mem0 and the real request builders. Only the two network
hops and the vector store are stubs.
"""
from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from acb_auth import console_resolve, member_proof
from acb_common import bind_run_context, run_context_scope
from acb_common.settings import get_settings
from acb_llm import routed
from acb_llm.routed import EMBED_DIMS, RoutedRefusal, embed_on_router
from acb_memory import graphiti_client, mem0_client

SECRET = "a-session-secret-of-this-test-only"
BOX_KEY = "llm-key-of-the-box"
DEPLOYMENT_KEY = "cc_depl_" + "f" * 24
ANA, BEN = "ana@acme.test", "ben@acme.test"


@pytest.fixture(autouse=True)
def _clean_context():
    import structlog

    structlog.contextvars.clear_contextvars()
    yield
    structlog.contextvars.clear_contextvars()


class FakeConsole:
    """The Console's embeddings door. It records the headers and the body."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.status = 200
        self.vector: list[float] = [0.5] * EMBED_DIMS
        self.count: int | None = None
        self.limits: list[float] = []

    def client(self, timeout: Any = None) -> httpx.AsyncClient:
        self.limits.append(timeout)
        return httpx.AsyncClient(transport=httpx.MockTransport(self._answer), timeout=5.0)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.calls.append({"path": request.url.path, "body": body, "headers": request.headers})
        if self.status != 200:
            return httpx.Response(self.status, json={"detail": "no credits"})
        n = len(body["input"]) if self.count is None else self.count
        # Out of order, so a reader that ignores `index` fails.
        rows = [{"index": i, "embedding": [*self.vector[:-1], float(i + 1)]}
                for i in reversed(range(n))]
        return httpx.Response(200, json={"data": rows})

    def who(self) -> list[tuple[str | None, str | None]]:
        return [(c["headers"].get("x-cc-member"), c["headers"].get("x-cc-member-proven"))
                for c in self.calls]


def _env(monkeypatch, **values: str) -> None:
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()


@pytest.fixture
def console(monkeypatch) -> Any:
    """A box that bills through the deployment key, as production does."""
    fake = FakeConsole()
    _env(monkeypatch, CUSTOMER_CONSOLE_URL="https://console.metorite.test",
         CUSTOMER_CONSOLE_ORG_KEY="", CUSTOMER_CONSOLE_DEPLOYMENT_KEY=DEPLOYMENT_KEY,
         CUSTOMER_CONSOLE_ROUTER_USES_DEPLOYMENT_KEY="true", ROUTER_SERVING_ENABLED="true",
         GATEWAY_SESSION_SECRET=SECRET, LITELLM_MASTER_KEY=BOX_KEY, MEM0_ENABLED="true",
         DATABASE_URL="postgresql://u:p@db.test:5432/x")
    monkeypatch.setattr(console_resolve, "_new_http_client", fake.client)
    yield fake
    get_settings.cache_clear()


@pytest.fixture
def org_key_box(console, monkeypatch) -> FakeConsole:
    """A box with an org key, which serves a call that names no member."""
    _env(monkeypatch, CUSTOMER_CONSOLE_ORG_KEY="cc_live_" + "a" * 24)
    return console


class FakeStore:
    """The vector store of Mem0. It keeps the vectors that Mem0 writes."""

    def __init__(self) -> None:
        self.inserted: list[list[float]] = []

    def insert(self, vectors: Any, payloads: Any = None, ids: Any = None) -> None:
        self.inserted += list(vectors)

    def search(self, *a: Any, **kw: Any) -> list[Any]:
        return []

    search_batch = keyword_search = list = search

    def get(self, *a: Any, **kw: Any) -> None:
        return None


class FakeGateway:
    """The gateway's ``/v1/chat/completions``, behind the sync client."""

    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.gate: threading.Barrier | None = None

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.gate is not None:
            self.gate.wait(timeout=20)
        return httpx.Response(200, json={
            "id": "c1", "object": "chat.completion", "created": 1, "model": "tier-fast",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {
                "role": "assistant", "content": '{"memory": [{"text": "likes tea"}]}'}}],
        })


@pytest.fixture
def gateway(monkeypatch) -> FakeGateway:
    import openai

    fake, real = FakeGateway(), openai.DefaultHttpxClient
    monkeypatch.setattr(openai, "DefaultHttpxClient", lambda **kw: real(
        transport=httpx.MockTransport(fake.answer), **kw))
    return fake


@pytest.fixture
def memory(console, gateway, monkeypatch) -> Any:
    """One ``MemoryClient`` on the REAL Mem0, with the store and telemetry off."""
    main = pytest.importorskip("mem0.memory.main")
    store = FakeStore()
    monkeypatch.setattr(main, "MEM0_TELEMETRY", False)
    monkeypatch.setattr(main, "capture_event", lambda *a, **kw: None)
    monkeypatch.setattr(main.VectorStoreFactory, "create", classmethod(lambda *a, **kw: store))
    monkeypatch.setattr(main, "extract_entities_batch", lambda texts, **kw: [[] for _ in texts])
    monkeypatch.setattr(main, "extract_entities", lambda text: [])

    async def _ok() -> bool:
        return True

    monkeypatch.setattr(mem0_client, "memory_tenancy_ok", _ok)
    client = mem0_client.MemoryClient()
    client.store = store
    return client


async def _as(member: str | None, work: Any, *, verified: bool = True) -> Any:
    """Run ``work()`` in the run context of *member*, as a job or a request does."""
    with run_context_scope():
        if member:
            bind_run_context(user=member, app="chat", member_verified=verified)
        return await work()


def _who(requests: list[httpx.Request]) -> list[tuple[str | None, str | None]]:
    """The member of each request, and the member that its proof names."""
    return [(r.headers.get("x-cc-member"), member_proof.verify_member(
        r.headers.get(member_proof.MEMBER_PROOF_HEADER), SECRET)) for r in requests]


def _add(memory: Any, scope: str) -> Any:
    return lambda: memory.add(scope, [{"role": "user", "content": "I like tea"}])


# ── Mem0 ────────────────────────────────────────────────────────────────────


async def test_two_members_in_turn_on_one_mem0_client(memory, gateway, console):
    """The scope key is the SAME, so it is not the source of the member.

    Mutation: put the member on the client, or read it from ``user_id`` -> red.
    """
    await _as(ANA, _add(memory, "agent:sales"))
    built = memory._client
    await _as(BEN, _add(memory, "agent:sales"))
    assert memory._client is built
    assert _who(gateway.calls) == [(ANA, ANA), (BEN, BEN)]
    # Each add embeds the messages, and then the facts.
    assert console.who() == [(ANA, "1")] * 2 + [(BEN, "1")] * 2
    assert [c["body"]["model"] for c in console.calls] == ["tier-embed"] * 4
    assert [len(v) for v in memory.store.inserted] == [EMBED_DIMS] * 2


async def test_two_members_at_the_same_time_on_one_mem0_client(memory, gateway, console):
    """Both chat requests are open at one moment: the barrier needs the two."""
    memory._get_client()
    gateway.gate = threading.Barrier(2)
    await asyncio.gather(_as(ANA, _add(memory, "a")), _as(BEN, _add(memory, "b")))
    assert sorted(_who(gateway.calls)) == [(ANA, ANA), (BEN, BEN)]
    assert sorted(console.who()) == [(ANA, "1")] * 2 + [(BEN, "1")] * 2


async def test_a_mem0_search_names_the_member(memory, console):
    await _as(ANA, lambda: memory.search("org:x", "tea"))
    assert console.who() == [(ANA, "1")]


async def test_a_mem0_search_runs_on_the_loop_that_owns_the_database_pool(
        memory, monkeypatch, org_key_box):
    """🔴 Task 7058. The Console client reads our directory through the one pool.

    A pooled connection belongs to one loop. On a second loop it breaks the next
    request that takes it. So Mem0's thread must not start a loop.
    """
    from acb_llm import routed

    loops = []

    async def on_a_loop(texts, *, timeout):
        loops.append(asyncio.get_running_loop())
        return [[0.1] * routed.EMBED_DIMS for _ in texts]

    monkeypatch.setattr(routed, "embed_on_router", on_a_loop)
    await memory.search("m", "what did we agree")
    assert loops and set(loops) == {asyncio.get_running_loop()}


async def test_a_delete_of_mem0_may_embed_too(memory, monkeypatch, org_key_box):
    """Mem0 embeds the name of an entity in a delete, and it hides a refusal."""
    from acb_llm import routed

    async def vectors(texts, *, timeout):
        return [[0.1] * routed.EMBED_DIMS for _ in texts]

    monkeypatch.setattr(routed, "embed_on_router", vectors)
    client, embedded = memory._get_client(), []

    def delete(memory_id):
        embedded.append(len(client.embedding_model.embed("Priya", "update")))

    pages = [{"results": [{"id": "m1"}]}, {"results": []}]
    monkeypatch.setattr(client, "delete", delete)
    monkeypatch.setattr(client, "get_all", lambda **_: pages.pop(0))
    await memory.delete("m0")
    assert await memory.delete_scope("org:x") == 1
    assert embedded == [routed.EMBED_DIMS] * 2


def test_a_loop_that_ends_does_not_hold_the_process(monkeypatch):
    """Mem0 tries each text again after a failure, so the second call can come
    when the loop stops. Python waits for that thread before it exits."""
    from acb_llm import routed

    ended, tries = threading.Event(), []

    async def slow(texts, *, timeout):
        await asyncio.sleep(60)

    def work():
        for _ in range(3):
            try:
                routed.embed_on_router_sync(["a"])
            except Exception as exc:
                tries.append(type(exc).__name__)
        ended.set()

    async def main():
        job = asyncio.create_task(routed.in_thread(work))
        await asyncio.sleep(0.1)
        return job

    monkeypatch.setattr(routed, "embed_on_router", slow)
    asyncio.run(main())
    assert ended.wait(10), "the thread still waits for a loop that ended"
    assert len(tries) == 3


async def test_an_answer_at_the_end_of_a_wait_step_is_not_lost(monkeypatch):
    """The step ends, and the answer arrives before the code looks at it."""
    from concurrent.futures import Future

    from acb_llm import routed

    class Late(Future):
        def result(self, timeout=None):
            if timeout is not None:
                self.set_result([[0.5]])
                raise TimeoutError
            return super().result()

    def sent(work, loop):
        work.close()
        return Late()

    monkeypatch.setattr(routed.asyncio, "run_coroutine_threadsafe", sent)
    assert await routed.in_thread(lambda: routed.embed_on_router_sync(["a"])) == [[0.5]]


async def test_many_waiting_threads_leave_the_default_pool_free(monkeypatch):
    """The loop looks up a host name on the default pool while the threads wait."""
    from acb_llm import routed

    async def with_a_lookup(texts, *, timeout):
        await asyncio.wait_for(asyncio.to_thread(lambda: None), 5)
        return [[0.1] for _ in texts]

    monkeypatch.setattr(routed, "embed_on_router", with_a_lookup)
    done = await asyncio.wait_for(asyncio.gather(*(
        routed.in_thread(lambda: routed.embed_on_router_sync(["a"])) for _ in range(80))), 20)
    assert len(done) == 80


async def test_the_sync_embedding_refuses_a_loop_and_an_unknown_thread():
    from acb_llm import routed

    with pytest.raises(RuntimeError, match="in_thread"):
        await asyncio.to_thread(routed.embed_on_router_sync, ["a"])

    async def on_the_loop():
        routed._HOME_LOOP.set(asyncio.get_running_loop())
        routed.embed_on_router_sync(["a"])

    with pytest.raises(RuntimeError, match="event loop"):
        await asyncio.create_task(on_the_loop())


async def test_a_job_with_no_member_names_nobody(memory, gateway, org_key_box):
    """After a member used the client, an unbound call carries no member."""
    await _as(ANA, _add(memory, ANA))
    gateway.calls.clear()
    org_key_box.calls.clear()
    await _as(None, _add(memory, ANA))
    assert _who(gateway.calls) == [(None, None)]
    assert member_proof.MEMBER_PROOF_HEADER not in gateway.calls[0].headers
    assert org_key_box.who() == [(None, None)] * 2


async def test_a_member_that_nobody_verified_gets_no_proof(memory, gateway, org_key_box):
    await _as(ANA, _add(memory, ANA), verified=False)
    assert _who(gateway.calls) == [(ANA, None)]
    assert org_key_box.who() == [(ANA, None)] * 2


async def test_mem0_holds_no_key_of_the_box(memory, monkeypatch):
    """The config that Mem0 keeps holds no key, so no client of its own can call.

    Mutation: put ``settings.litellm_master_key`` back in the config -> red.
    """
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-of-the-platform")
    client = memory._get_client()
    assert client.config.llm.config["api_key"] == mem0_client._NO_KEY
    assert client.config.embedder.config["api_key"] == mem0_client._NO_KEY
    assert client.llm.client.api_key == BOX_KEY
    assert str(client.llm.client.base_url).startswith(get_settings().litellm_base_url)
    assert isinstance(client.embedding_model, mem0_client._RouterEmbedder)
    # The telemetry of Mem0 reads the size here.
    assert client.embedding_model.config.embedding_dims == EMBED_DIMS


@pytest.mark.parametrize("gone", ["client", "embedding_model"])
def test_a_mem0_that_renamed_a_client_does_not_start(console, gone):
    memory = SimpleNamespace(llm=SimpleNamespace(client=1), embedding_model=2)
    delattr(memory.llm if gone == "client" else memory, gone)
    with pytest.raises(RuntimeError, match="mem0 changed"):
        mem0_client._route_as_the_run(memory, get_settings())


async def test_a_wrong_size_never_reaches_the_mem0_store(memory, console):
    console.vector = [0.5] * 768
    await _as(ANA, _add(memory, ANA))
    assert memory.store.inserted == []
    assert await _as(ANA, lambda: memory.search(ANA, "tea")) == []


# ── Graphiti ────────────────────────────────────────────────────────────────


async def test_the_graphiti_embedder_names_the_member(console):
    from graphiti_core.embedder.client import EMBEDDING_DIM, EmbedderClient

    embedder = graphiti_client.router_embedder()
    assert isinstance(embedder, EmbedderClient)
    one, two = await asyncio.gather(
        _as(ANA, lambda: embedder.create(input_data=["a fact"])),
        _as(BEN, lambda: embedder.create_batch(["b", "c"])))
    assert len(one) == EMBEDDING_DIM and [len(v) for v in two] == [EMBEDDING_DIM] * 2
    assert sorted((*w, len(c["body"]["input"])) for w, c in
                  zip(console.who(), console.calls, strict=True)) == [(ANA, "1", 1), (BEN, "1", 2)]


async def test_graphiti_starts_with_that_embedder(console, monkeypatch):
    """Mutation: give Graphiti an ``OpenAIEmbedder`` with the key -> red."""
    core = pytest.importorskip("graphiti_core")
    seen: dict[str, Any] = {}

    class Core:
        def __init__(self, *a: Any, **kw: Any) -> None:
            seen.update(kw)

        async def build_indices_and_constraints(self) -> None:
            return None

    async def _ok() -> bool:
        return True

    monkeypatch.setattr(core, "Graphiti", Core)
    monkeypatch.setattr(graphiti_client, "memory_tenancy_ok", _ok)
    _env(monkeypatch, GRAPHITI_ENABLED="true", NEO4J_PASSWORD="x")
    assert await graphiti_client.GraphitiClient()._get_graphiti() is not None
    await _as(ANA, lambda: seen["embedder"].create("a fact"))
    assert console.who() == [(ANA, "1")]


@pytest.fixture
async def real_graphiti(console, monkeypatch) -> Any:
    """The REAL ``Graphiti``, on a box with no vendor key and no Neo4j."""
    core = pytest.importorskip("graphiti_core.graphiti")
    from graphiti_core.driver.neo4j_driver import Neo4jDriver

    class NoDatabase(Neo4jDriver):
        async def build_indices_and_constraints(self, delete_existing: bool = False) -> None:
            return None

    async def _ok() -> bool:
        return True

    monkeypatch.setattr(core, "Neo4jDriver", NoDatabase)
    monkeypatch.setattr(core.Graphiti, "_capture_initialization_telemetry", lambda self: None)
    monkeypatch.setattr(graphiti_client, "memory_tenancy_ok", _ok)
    for name in ("OPENAI_API_KEY", "OPENAI_ADMIN_KEY"):
        monkeypatch.delenv(name, raising=False)
    _env(monkeypatch, GRAPHITI_ENABLED="true", NEO4J_PASSWORD="x")
    client = graphiti_client.GraphitiClient()
    yield client
    await client.close()


async def test_graphiti_starts_on_a_box_with_no_vendor_key(real_graphiti):
    """Its default reranker needs OPENAI_API_KEY, so the start failed.

    Mutation: drop ``cross_encoder`` -> ``graphiti.init_failed`` -> red.
    """
    graph = await real_graphiti._get_graphiti()
    assert graph is not None
    reranker = graph.cross_encoder
    assert reranker.client is graph.llm_client.client
    assert str(reranker.client.base_url).startswith(get_settings().litellm_base_url)
    assert reranker.config.model == graph.llm_client.model == graphiti_client.GRAPH_TIER


async def test_a_graphiti_search_asks_no_model_to_rank(real_graphiti, monkeypatch):
    """The Router refuses the ``logprobs`` of the reranker with 422, so a
    search that needs it would find nothing. Ours orders its rows with RRF."""
    from graphiti_core import graphiti as core
    from graphiti_core.search.search_config import EdgeReranker, SearchResults

    seen: list[Any] = []

    async def _search(clients: Any, query: str, groups: Any, config: Any, *a: Any, **kw: Any) -> Any:
        seen.append((config, await clients.embedder.create([query])))
        return SearchResults()

    monkeypatch.setattr(core, "search", _search)
    await _as(ANA, lambda: real_graphiti.search("tea", organization_id="o1"))
    [(config, _vector)] = seen
    assert config.edge_config.reranker is EdgeReranker.rrf
    assert config.node_config is config.community_config is config.episode_config is None


# ── How long a call may wait ────────────────────────────────────────────────


async def test_a_mem0_search_waits_2_s_and_a_write_20_s(memory, console):
    """Mem0 says "search" in the first embedding of an ``add`` too.

    Mutation: choose the limit from ``memory_action`` -> the write is red.
    """
    await _as(ANA, lambda: memory.search(ANA, "tea"))
    assert console.limits == [2.0]
    console.limits.clear()
    await _as(ANA, _add(memory, ANA))
    assert console.limits == [routed.EMBED_TIMEOUT_S] * 2 == [20.0] * 2


async def test_a_graphiti_search_waits_2_s_and_a_write_20_s(real_graphiti, console, monkeypatch):
    from graphiti_core import graphiti as core
    from graphiti_core.search.search_config import SearchResults

    async def _search(clients: Any, query: str, *a: Any, **kw: Any) -> Any:
        await clients.embedder.create([query])
        return SearchResults()

    monkeypatch.setattr(core, "search", _search)
    await _as(ANA, lambda: real_graphiti.search("tea", organization_id="o1"))
    assert console.limits == [2.0]
    graph = await real_graphiti._get_graphiti()
    await _as(ANA, lambda: graph.embedder.create("a fact"))
    assert console.limits == [2.0, 20.0]


async def test_the_limit_is_the_whole_time_of_a_request(console, monkeypatch):
    """``httpx`` counts each socket step apart, so a slow trickle never ends.

    Mutation: drop ``asyncio.timeout`` -> this waits 30 s -> red.
    """
    async def _slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(30)
        return httpx.Response(200, json={})

    monkeypatch.setattr(console_resolve, "_new_http_client", lambda t: httpx.AsyncClient(
        transport=httpx.MockTransport(_slow), timeout=t))
    with pytest.raises(console_resolve.ConsoleRouterUnavailable, match="embed_timeout"):
        async with asyncio.timeout(5):
            await _as(ANA, lambda: embed_on_router(["a"], timeout=0.05))


# ── The capability index ────────────────────────────────────────────────────


async def test_the_capability_index_names_the_member(console):
    from gateway.routes.tasks import capability

    vectors = await _as(ANA, lambda: capability._embed(["python", "welding"]))
    assert console.who() == [(ANA, "1")]
    # The order of the texts, whatever the order of the answer.
    assert [v[-1] for v in vectors] == [1.0, 2.0]


@pytest.mark.parametrize(("asks", "bound", "reported"), [
    ("people", None, "people"), ("tasks", None, "tasks"), ("tasks", "chat", "chat"),
])
async def test_the_usage_row_names_the_app_that_asks(
        console, monkeypatch, asks, bound, reported):
    """With no name, the embed door reports Knowledge. A bound app wins."""
    from gateway.routes.tasks import capability

    monkeypatch.setattr(capability, "_semantic_enabled", lambda: True)
    with run_context_scope():
        bind_run_context(user=ANA, app=bound, member_verified=True)
        await capability.semantic_scores(None, "python", app=asks)
    assert [c["headers"].get("x-cc-module") for c in console.calls] == [reported]
    assert console.who() == [(ANA, "1")]


@pytest.mark.parametrize("fault", ["size", "refused", "unwired", "no member"])
async def test_the_capability_index_falls_back_to_words(console, monkeypatch, fault):
    """``{}`` makes ``ai._annotate`` and the People search keep the word order."""
    from gateway.routes.tasks import capability

    monkeypatch.setattr(capability, "_semantic_enabled", lambda: True)
    if fault == "size":
        console.vector = [0.5] * 768
    elif fault == "refused":
        console.status = 402
    elif fault == "unwired":
        _env(monkeypatch, CUSTOMER_CONSOLE_URL="")
    who = None if fault == "no member" else ANA
    # The database is None, so a query that runs with no vector fails.
    assert await _as(who, lambda: capability._embed(["python"])) is None
    assert await _as(who, lambda: capability.semantic_scores(None, "python")) == {}


# ── The shared call ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("fault", ["short", "long", "zero", "count", "text"])
async def test_a_vector_that_a_store_cannot_hold_is_refused(console, monkeypatch, fault):
    console.vector = {"short": [0.5] * 768, "long": [0.5] * 3072}.get(fault, console.vector)
    if fault == "count":
        console.count = 1
    if fault in ("zero", "text"):
        value: Any = 0.0 if fault == "zero" else "x"

        async def _bad(payload: Any, **kw: Any) -> Any:
            return 200, {"data": [{"index": i, "embedding": [value] * EMBED_DIMS} for i in (0, 1)]}

        monkeypatch.setattr(console_resolve, "embeddings_on_console", _bad)
    with pytest.raises(RoutedRefusal, match="wrong shape"):
        await _as(ANA, lambda: embed_on_router(["a", "b"]))


async def test_a_refusal_keeps_its_status(console):
    console.status = 402
    with pytest.raises(RoutedRefusal) as caught:
        await _as(ANA, lambda: embed_on_router(["a"]))
    assert caught.value.status == 402


async def test_many_texts_go_in_batches_and_keep_their_order(console):
    texts = [str(i) for i in range(routed.EMBED_BATCH + 3)]
    vectors = await _as(ANA, lambda: embed_on_router(texts))
    assert [len(c["body"]["input"]) for c in console.calls] == [routed.EMBED_BATCH, 3]
    assert [v[-1] for v in vectors[-3:]] == [1.0, 2.0, 3.0]


def test_the_package_and_the_gateway_ask_for_the_same_vector():
    """The package cannot import the gateway, so the two hold one value each."""
    from gateway.kb_index import embed

    assert (routed.EMBED_TIER, routed.EMBED_MODEL, EMBED_DIMS) == (
        embed.EMBED_TIER, embed.EMBED_MODEL, embed.EMBED_DIMS)
    assert (routed.EMBED_BATCH, routed.EMBED_MAX_CHARS) == (embed.BATCH, embed.MAX_TEXT_CHARS)


# ── A box with no Router ────────────────────────────────────────────────────


@pytest.mark.direct_arm_guard
async def test_a_production_box_with_no_router_is_refused(console, monkeypatch):
    _env(monkeypatch, CUSTOMER_CONSOLE_URL="", ACB_ENV="prod")
    with pytest.raises(console_resolve.ConsoleRouterUnavailable, match="unrouted"):
        await _as(ANA, lambda: embed_on_router(["a"]))


@pytest.mark.direct_arm_guard
async def test_a_dev_box_with_no_router_asks_its_local_router(console, monkeypatch):
    seen: list[tuple[str, dict[str, str], dict[str, Any]]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
            out = json.dumps({"data": [{"index": 0, "embedding": [0.5] * EMBED_DIMS}]}).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a: Any) -> None:
            return None

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        _env(monkeypatch, CUSTOMER_CONSOLE_URL="", ACB_ENV="dev",
             LITELLM_BASE_URL=f"http://127.0.0.1:{server.server_port}")
        assert len((await _as(ANA, lambda: embed_on_router(["a"])))[0]) == EMBED_DIMS
    finally:
        server.shutdown()
        server.server_close()
    [(path, headers, body)] = seen
    assert path == "/v1/embeddings"
    assert headers["authorization"] == f"Bearer {BOX_KEY}"
    assert body == {"model": "text-embedding-3-small", "input": ["a"]}
    assert not console.calls
