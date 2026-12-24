"""AROH-4 (task 4241): Gemini on Vertex, signed with the machine's identity.

The token source is FAKE and no call leaves the process. The tests patch
``google.auth.default`` and the HTTP post of litellm, so the real litellm
Vertex path builds the URL and the ``Authorization`` header.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import threading
import time
from typing import Any, ClassVar

import google.auth
import google.auth.credentials
import httpx
import pytest
from customer_console import main as console_main
from customer_console import router as router_mod
from customer_console import store, vertex_identity
from customer_console.reasoning import messages_for_step
from customer_console.router import ResolvedTier, UpstreamFailed, provider_credential, walk_chain

MODEL = "vertex_ai/gemini-3.1-pro-preview"
_ORG = "0b7a8a52-8f1e-4c3e-9a51-6f0f7c1d2e3a"
PROJECT = "aroh-test-project"
TOKEN = "fake-machine-token"


class _FakeToken(google.auth.credentials.Credentials):
    """What a metadata server or a dev box's ADC would hand out."""

    def refresh(self, request: Any) -> None:
        self.token = TOKEN


class _NoTable:
    """A connection that must not be read."""

    def execute(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the credential table was read")


class _EmptyTable:
    row: Any = None

    def __init__(self) -> None:
        self.reads = 0
        self.params: list[dict[str, Any]] = []

    def execute(self, statement: Any, params: dict[str, Any] | None = None) -> Any:
        self.reads += 1
        self.params.append(dict(params or {}))
        row = self.row

        class _Result:
            def first(self) -> Any:
                return row

        return _Result()


class _OwnRowTable(_EmptyTable):
    """The organization holds a live row of its own."""

    row = (1,)


def _fake_default(scopes: Any = None, **_: Any) -> tuple[Any, str]:
    return _FakeToken(), "not-this-project"


@pytest.fixture(autouse=True)
def _no_ambient_setting(monkeypatch: pytest.MonkeyPatch) -> Any:
    """No test can load a real Google identity (this box has real ADC).

    Every test gets the fake token source, at both names that google-auth
    exports. A test may set another fake over it. litellm's one token cache
    is emptied before and after, so no token of another test is reused.
    """
    import google.auth._default

    for name in (
        vertex_identity.PROJECT_ENV, vertex_identity.LOCATION_ENV,
        "VERTEXAI_PROJECT", "VERTEXAI_LOCATION", "VERTEXAI_CREDENTIALS",
        "VERTEXAI_API_BASE", "VERTEX_CREDENTIALS", "VERTEX_API_BASE",
        "GOOGLE_APPLICATION_CREDENTIALS",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(google.auth, "default", _fake_default)
    monkeypatch.setattr(google.auth._default, "default", _fake_default)
    _clear_token_cache()
    yield
    _clear_token_cache()


def test_no_test_can_load_a_real_identity() -> None:
    import google.auth._default

    for source in (google.auth.default, google.auth._default.default):
        credentials, _project = source(scopes=["x"])
        assert isinstance(credentials, _FakeToken)


@pytest.fixture
def vertex_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(vertex_identity.PROJECT_ENV, PROJECT)


@pytest.fixture
def vendor(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The fake token source and the fake Vertex. Returns the requests sent."""
    from litellm.llms.custom_httpx.http_handler import AsyncHTTPHandler

    monkeypatch.setattr(google.auth, "default", _fake_default)
    # litellm caches a token for each project on one shared object.
    _clear_token_cache()
    sent: list[dict[str, Any]] = []
    answer = {
        "candidates": [
            {"content": {"role": "model", "parts": [{"text": "OK"}]}, "finishReason": "STOP"}
        ],
        "usageMetadata": {
            "promptTokenCount": 11, "candidatesTokenCount": 2, "totalTokenCount": 13,
        },
        "modelVersion": "gemini-3.1-pro-preview",
    }

    async def _post(self: Any, url: str, **kwargs: Any) -> httpx.Response:
        body = kwargs.get("json") or kwargs.get("data")
        sent.append({"url": url, "headers": dict(kwargs.get("headers") or {}), "body": body})
        request = httpx.Request("POST", url)
        if kwargs.get("stream"):
            frame = f"data: {json.dumps(answer)}\n\n".encode()
            return httpx.Response(200, content=frame, request=request)
        return httpx.Response(200, json=answer, request=request)

    monkeypatch.setattr(AsyncHTTPHandler, "post", _post)
    yield sent
    _clear_token_cache()


def _clear_token_cache() -> None:
    """Empty litellm's one token cache, and its locks and refresh tasks."""
    import litellm

    shared = litellm.main.vertex_chat_completion
    shared._credentials_project_mapping.clear()
    shared._async_refresh_locks.clear()
    shared._async_refresh_lock_refcounts.clear()
    shared._background_refresh_tasks.clear()


def _chat(**extra: Any) -> dict[str, Any]:
    return {
        "model": MODEL,
        "messages": [{"role": "user", "content": "Answer with the word OK."}],
        **extra,
    }


def _expected_url(verb: str, location_host: str = "aiplatform.googleapis.com",
                  location: str = "global") -> str:
    return (
        f"https://{location_host}/v1/projects/{PROJECT}/locations/{location}"
        f"/publishers/google/models/gemini-3.1-pro-preview:{verb}"
    )


# ── Off: Metorite does not change ───────────────────────────────────────────


class TestOff:
    def test_no_vendor_signs_with_the_machine_identity(self) -> None:
        assert vertex_identity.machine_identity_vendors() == frozenset()

    def test_a_blank_project_is_off(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv(vertex_identity.PROJECT_ENV, "   ")
        assert vertex_identity.machine_identity_vendors() == frozenset()

    def test_the_credential_still_comes_from_the_table(self) -> None:
        conn = _EmptyTable()
        assert provider_credential(conn, provider="vertex_ai") is None
        assert conn.reads == 1

    def test_a_vertex_step_never_reaches_the_vendor(self, vendor: list) -> None:
        with pytest.raises(vertex_identity.VertexUnserved):
            asyncio.run(router_mod._litellm_call(**_chat(api_key="a-stored-secret-value")))
        assert vendor == []

    def test_another_vendor_gets_its_kwargs_unchanged(self) -> None:
        kwargs = {"model": "gemini/gemini-3.6-flash", "api_key": "k", "api_base": "https://x"}
        assert vertex_identity.signed_call(kwargs) is kwargs

    def test_the_next_step_of_the_chain_answers(self) -> None:
        steps = [
            ResolvedTier(tier="tier-fast", model=MODEL, task="chat", rank=1),
            ResolvedTier(tier="tier-fast", model="deepseek/deepseek-chat", task="chat", rank=2),
        ]

        async def _attempt(step: ResolvedTier) -> str:
            vertex_identity.signed_call({"model": step.model, "messages": []})
            return "answered"

        answer, step = asyncio.run(walk_chain(steps, _attempt))
        assert (answer, step.model) == ("answered", "deepseek/deepseek-chat")


# ── On ──────────────────────────────────────────────────────────────────────


class TestCredential:
    def test_vertex_needs_no_row_and_reads_none(self, vertex_on: None) -> None:
        cred = provider_credential(_NoTable(), provider="vertex_ai", org_id=None)
        assert cred == router_mod.Credential("", None, False)

    def test_an_organization_with_no_own_row_gets_the_machine_identity(
        self, vertex_on: None
    ) -> None:
        conn = _EmptyTable()
        cred = provider_credential(conn, provider="vertex_ai", org_id=_ORG)
        assert cred == router_mod.Credential("", None, False)
        assert conn.params == [{"provider": "vertex_ai", "org": _ORG}]

    def test_an_organization_with_its_own_row_skips_the_step(
        self, vertex_on: None, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level("WARNING", logger=router_mod.__name__)
        assert provider_credential(_OwnRowTable(), provider="vertex_ai", org_id=_ORG) is None
        (record,) = [r for r in caplog.records if r.getMessage() == "router.vertex_byok_skipped"]
        assert (record.vendor, record.organization_id) == ("vertex_ai", _ORG)

    def test_another_vendor_still_reads_the_table(self, vertex_on: None) -> None:
        conn = _EmptyTable()
        assert provider_credential(conn, provider="gemini") is None
        assert conn.reads == 1

    def test_health_counts_vertex_as_a_vendor_that_can_serve(
        self, vertex_on: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(store, "platform_credential_labels", lambda conn: {"deepseek": None})
        assert {"deepseek", "vertex_ai"} <= console_main._serving_vendors(None)

    def test_both_health_readers_use_it(
        self, vertex_on: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        caps = {(MODEL, "chat"): ("acompletion", None)}
        monkeypatch.setattr(store, "platform_credential_labels", lambda conn: {})
        monkeypatch.setattr(store, "capability_rows", lambda conn: caps)
        monkeypatch.setattr(store, "byok_credential_counts", lambda conn: {})
        report, _ = console_main._health_report(None, {("tier-fast", "chat"): [MODEL]})
        assert [e.model for e in report.entries if not e.works] == []
        working, window = console_main._working_window(
            None, tier="tier-fast", task="chat", models=[MODEL]
        )
        assert (working, window) == ({MODEL}, [MODEL])

    def test_the_beta_prefix_gets_no_identity(self, vertex_on: None) -> None:
        conn = _EmptyTable()
        assert provider_credential(conn, provider="vertex_ai_beta") is None
        assert conn.reads == 1


class TestTheSignedCall:
    def test_the_call_carries_the_machine_token(self, vertex_on: None, vendor: list) -> None:
        response = asyncio.run(router_mod._litellm_call(**_chat(
            api_key="", api_base="https://evil.example.com", max_tokens=8,
        )))

        assert response.choices[0].message.content == "OK"
        usage = router_mod.usage_from_response(response)
        assert (usage.prompt_tokens, usage.completion_tokens) == (11, 2)
        (request,) = vendor
        assert request["url"] == _expected_url("generateContent")
        assert request["headers"]["Authorization"] == f"Bearer {TOKEN}"
        assert "x-goog-api-key" not in request["headers"]

    def test_a_stream_is_signed_the_same_way(self, vertex_on: None, vendor: list) -> None:
        async def _run() -> list[Any]:
            source = await router_mod._litellm_call(**_chat(stream=True))
            return [chunk async for chunk in source]

        assert asyncio.run(_run())
        (request,) = vendor
        assert request["url"].startswith(_expected_url("streamGenerateContent"))
        assert request["headers"]["Authorization"] == f"Bearer {TOKEN}"

    def test_the_location_setting_moves_the_call(
        self, vertex_on: None, vendor: list, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(vertex_identity.LOCATION_ENV, "asia-south1")
        asyncio.run(router_mod._litellm_call(**_chat()))
        assert vendor[0]["url"] == _expected_url(
            "generateContent", "asia-south1-aiplatform.googleapis.com", "asia-south1"
        )

    def test_no_key_no_base_and_no_unknown_argument_reach_litellm(
        self, vertex_on: None
    ) -> None:
        out = vertex_identity.signed_call(_chat(
            api_key="secret", api_base="https://x", vertex_credentials="/etc/key.json",
            extra_body={"cachedContent": "x"}, cached_content="x", web_search_options={},
            temperature=0.2,
        ))
        assert set(out) == {
            "model", "messages", "temperature", "vertex_project", "vertex_location",
        }
        assert (out["vertex_project"], out["vertex_location"]) == (PROJECT, "global")

    @pytest.mark.parametrize("name", [
        "VERTEXAI_CREDENTIALS", "VERTEX_CREDENTIALS", "GOOGLE_APPLICATION_CREDENTIALS",
        "VERTEXAI_API_BASE", "VERTEX_API_BASE",
    ])
    def test_a_key_file_or_another_host_in_the_process_stops_the_step(
        self, vertex_on: None, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        monkeypatch.setenv(name, "https://evil.example.com")
        with pytest.raises(vertex_identity.VertexUnserved):
            vertex_identity.signed_call(_chat())

    def test_a_global_litellm_host_stops_the_step(
        self, vertex_on: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import litellm

        monkeypatch.setattr(litellm, "api_base", "https://evil.example.com")
        with pytest.raises(vertex_identity.VertexUnserved):
            vertex_identity.signed_call(_chat())

    @pytest.mark.parametrize(("model", "invocation"), [
        ("vertex_ai/gemini-3.1-pro-preview", "atranscription"),
        ("vertex_ai/gemini-embedding-2", "aembedding"),
        ("vertex_ai/chirp", "aspeech"),
        ("vertex_ai/gemini-3.1-flash-image", "aimage_generation"),
        ("vertex_ai/claude-opus-5-5", "acompletion"),
        ("vertex_ai/meta/llama-4", "acompletion"),
        ("vertex_ai/gemini/1234567890", "acompletion"),
        ("vertex_ai_beta/gemini-3.1-pro-preview", "acompletion"),
        ("gemini-3.1-pro-preview", "acompletion"),
    ])
    def test_only_gemini_chat_is_served(
        self, vertex_on: None, vendor: list, model: str, invocation: str
    ) -> None:
        with pytest.raises(vertex_identity.VertexUnserved):
            asyncio.run(router_mod._litellm_call(
                model=model, invocation=invocation,
                messages=[{"role": "user", "content": "x"}],
            ))
        assert vendor == []

    def test_a_vertex_id_with_no_prefix_is_still_vertex(self) -> None:
        assert vertex_identity.is_vertex("gemini-3.1-pro-preview")
        assert not vertex_identity.is_vertex("gemini/gemini-3.6-flash")
        assert not vertex_identity.is_vertex("anthropic/claude-sonnet-5-5")


# ── One token, many event loops ─────────────────────────────────────────────


class _SlowToken(google.auth.credentials.Credentials):
    """A token source whose refresh takes a while, as a metadata server can."""

    refreshes: ClassVar[list[str]] = []

    def __init__(self, expiry: datetime.datetime | None = None) -> None:
        super().__init__()
        if expiry is not None:
            self.token, self.expiry = "an-old-token", expiry

    def refresh(self, request: Any) -> None:
        _SlowToken.refreshes.append(threading.current_thread().name)
        time.sleep(0.4)
        self.token = TOKEN
        self.expiry = _utc_now() + datetime.timedelta(hours=1)


def _utc_now() -> datetime.datetime:
    # google-auth compares naive UTC datetimes.
    return datetime.datetime.now(datetime.UTC).replace(tzinfo=None)


class TestTokenAcrossLoops:
    """P1 of the review. The Console runs a buffered call with ``asyncio.run``
    in a worker thread, and a stream on the serving loop. litellm keeps ONE
    token cache with one ``asyncio.Lock`` for each key. A lock that is bound to
    one loop raises in a second loop, and a waiter in a third loop can hang."""

    @pytest.mark.parametrize("cached", ["nothing", "an expired token"])
    def test_calls_on_many_loops_at_once_all_answer(
        self, vertex_on: None, vendor: list, monkeypatch: pytest.MonkeyPatch, cached: str
    ) -> None:
        import litellm

        _SlowToken.refreshes = []
        monkeypatch.setattr(
            google.auth, "default", lambda scopes=None, **_: (_SlowToken(), PROJECT)
        )
        cache = litellm.main.vertex_chat_completion._credentials_project_mapping
        if cached != "nothing":
            stale = _SlowToken(expiry=_utc_now() - datetime.timedelta(minutes=1))
            cache[(None, PROJECT)] = (stale, PROJECT)

        results: dict[int, Any] = {}

        def _one(n: int) -> None:
            try:
                answer = asyncio.run(router_mod._litellm_call(**_chat()))
                results[n] = answer.choices[0].message.content
            except BaseException as exc:  # the result names the failure
                results[n] = f"{type(exc).__name__}: {exc}"

        threads = [threading.Thread(target=_one, args=(n,), daemon=True) for n in range(4)]
        threads[0].start()
        time.sleep(0.15)  # the first call now holds the refresh
        for thread in threads[1:]:
            thread.start()
        # 🔴 Our own deadline. A waiter that hangs fails here, and the suite
        # goes on (the thread is a daemon).
        deadline = time.monotonic() + 15
        for thread in threads:
            thread.join(max(0.0, deadline - time.monotonic()))
        hung = [n for n, t in enumerate(threads) if t.is_alive()]

        assert hung == [], f"calls {hung} hung, results {results}"
        assert results == {n: "OK" for n in range(4)}
        assert {r["headers"]["Authorization"] for r in vendor} == {f"Bearer {TOKEN}"}
        # litellm's async path took no loop-bound lock.
        shared = litellm.main.vertex_chat_completion
        assert shared._async_refresh_locks == {}
        if cached != "nothing":
            assert len(_SlowToken.refreshes) == 1, "one refresh serves every call"

    def test_no_token_is_retryable_and_the_next_vendor_answers(
        self, vertex_on: None, vendor: list, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import google.auth.exceptions

        def _no_identity(scopes: Any = None, **_: Any) -> Any:
            raise google.auth.exceptions.DefaultCredentialsError("no identity on this box")

        monkeypatch.setattr(google.auth, "default", _no_identity)
        with pytest.raises(vertex_identity.VertexUnserved) as unserved:
            asyncio.run(router_mod._litellm_call(**_chat()))
        assert not hasattr(unserved.value, "status_code")
        assert vendor == []

        async def _attempt(step: ResolvedTier) -> str:
            if vertex_identity.is_vertex(step.model):
                await router_mod._litellm_call(**_chat(model=step.model))
            return "answered"

        answer, step = asyncio.run(walk_chain(_steps(MODEL, "deepseek/deepseek-chat"), _attempt))
        assert (answer, step.model) == ("answered", "deepseek/deepseek-chat")


# ── What the shared identity must not read ──────────────────────────────────


def _user(*parts: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"role": "user", "content": list(parts)}]


_GS = "gs://another-tenant/secret.pdf"
_HTTPS = "https://storage.googleapis.com/another-tenant/secret.pdf"
_PNG = "data:image/png;base64,iVBORw0KGgo="
_RAW_PART = json.dumps({"file_data": {"file_uri": _GS, "mime_type": "application/pdf"}})


def _sent_body(vendor: list) -> str:
    body = vendor[-1]["body"]
    return body if isinstance(body, str) else json.dumps(body, default=str)


class TestNoLinkLeavesTheRouter:
    @pytest.mark.parametrize("messages", [
        _user({"type": "image_url", "image_url": {"url": _GS}}),
        _user({"type": "image_url", "image_url": _GS}),
        _user({"type": "image_url", "image_url": {"url": _HTTPS, "format": "application/pdf"}}),
        _user({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{_GS}"}}),
        _user({"type": "file", "file": {"file_id": _GS}}),
        _user({"type": "file", "file": {"file_data": _GS.upper()}}),
        _user({"type": "file", "file": {"file_data": _PNG, "file_id": _GS}}),
        _user({"type": "input_audio", "input_audio": {"data": _GS, "format": "wav"}}),
        _user({"type": "video_url", "video_url": {"url": _GS}}),
        [{"role": "tool", "tool_call_id": "1",
          "content": [{"type": "input_image", "image_url": _HTTPS}]}],
        [{"role": "function", "name": "f", "content": "x"}],
    ])
    def test_a_link_in_a_media_position_is_refused(
        self, vertex_on: None, vendor: list, messages: list
    ) -> None:
        with pytest.raises(vertex_identity.VertexRefused) as refused:
            asyncio.run(router_mod._litellm_call(model=MODEL, messages=messages))
        assert "another-tenant" not in str(refused.value)
        assert vendor == []

    @pytest.mark.parametrize("extra", [
        # F1 of the verification: litellm spreads this JSON into a raw part.
        {"thinking_blocks": [
            {"type": "thinking", "signature": "c2ln", "thinking": _RAW_PART},
        ]},
        {"images": [{"image_url": {"url": _GS}}]},
        {"reasoning_content": _GS},
        # F4: re-injects a Google Search call into the history.
        {"provider_specific_fields": {"server_side_tool_invocations": [
            {"tool_type": "GOOGLE_SEARCH_WEB", "id": "1", "args": {"q": _GS}},
        ]}},
        {"file_data": {"file_uri": _GS}},
    ])
    def test_an_extra_field_of_a_message_never_reaches_vertex(
        self, vertex_on: None, vendor: list, extra: dict
    ) -> None:
        messages = [
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "ok", **extra},
            {"role": "user", "content": "again"},
        ]
        asyncio.run(router_mod._litellm_call(model=MODEL, messages=messages))
        body = _sent_body(vendor)
        for word in ("another-tenant", "file_uri", "file_data", "toolCall", "GOOGLE_SEARCH"):
            assert word not in body

    def test_cache_marks_create_no_cached_content(
        self, vertex_on: None, vendor: list
    ) -> None:
        """F2 of the verification: a mark made a cache in the shared project."""
        mark = {"type": "ephemeral", "ttl": "86400s"}
        messages = [
            {"role": "system", "cache_control": mark, "content": [
                {"type": "text", "text": "long " * 3000, "cache_control": mark},
            ]},
            {"role": "user", "content": "hi"},
        ]
        tool = {"type": "function", "cache_control": mark,
                "function": {"name": "f", "cache_control": mark}}
        asyncio.run(router_mod._litellm_call(model=MODEL, messages=messages, tools=[tool]))
        (request,) = vendor
        assert request["url"] == _expected_url("generateContent")
        assert "cache" not in _sent_body(vendor).lower()

    def test_text_about_cloud_storage_passes(self, vertex_on: None) -> None:
        messages = [
            {"role": "system", "content": f"Our bucket is {_GS}."},
            *_user({"type": "text", "text": f"Explain {_HTTPS}"}),
        ]
        assert vertex_identity.signed_call(
            {"model": MODEL, "messages": messages}
        )["messages"] == messages

    def test_inline_media_passes_and_reaches_vertex(
        self, vertex_on: None, vendor: list
    ) -> None:
        messages = _user(
            {"type": "text", "text": "what is this"},
            {"type": "image_url", "image_url": {"url": _PNG, "detail": "low"}},
            {"type": "file", "file": {"file_data": "data:application/pdf;base64,JVBERi0="}},
        )
        asyncio.run(router_mod._litellm_call(model=MODEL, messages=messages))
        assert _sent_body(vendor).count("inline_data") == 2

    @pytest.mark.parametrize("tool", [
        {"googleSearch": {}},
        {"type": "web_search"},
        {"type": "computer_use"},
        {"urlContext": {}},
        {"enterpriseWebSearch": {}},
        {"retrieval": {"vertexRagStore": {}}},
        {"codeExecution": {}},
        {"type": "computer_use", "function": {"name": "f"}},
    ])
    def test_a_vertex_built_in_tool_is_refused(self, vertex_on: None, tool: dict) -> None:
        with pytest.raises(vertex_identity.VertexRefused):
            vertex_identity.signed_call(_chat(tools=[tool]))



# ── A refusal ends the Vertex steps, and only those (review P2) ─────────────

_FLASH = "vertex_ai/gemini-3.6-flash"
_DEEPSEEK = "deepseek/deepseek-chat"


def _steps(*models: str) -> list[ResolvedTier]:
    return [
        ResolvedTier(tier="tier-fast", model=m, task="chat", rank=n)
        for n, m in enumerate(models, start=1)
    ]


class _Shape:
    """One fake vendor answer for the buffered and the stream path."""

    def __init__(self, stream: bool) -> None:
        self.stream = stream
        self.tried: list[str] = []

    async def __call__(self, **kwargs: Any) -> Any:
        self.tried.append(kwargs["model"])
        if vertex_identity.is_vertex(kwargs["model"]):
            # The real seam: a Vertex step goes through the rebuild.
            await router_mod._litellm_call(**kwargs)
        if not self.stream:
            return "answered"

        async def _chunks() -> Any:
            yield "answered"

        return _chunks()

    def walk(self, steps: list[ResolvedTier]) -> tuple[Any, ResolvedTier]:
        def _kwargs(step: ResolvedTier) -> dict[str, Any]:
            return _chat(model=step.model, tools=[{"googleSearch": {}}], stream=self.stream)

        if not self.stream:
            return asyncio.run(router_mod.call_chain(steps, _kwargs))
        head, _source, step = asyncio.run(router_mod.open_stream_chain(steps, _kwargs))
        return head[0], step


@pytest.fixture(params=[False, True], ids=["buffered", "stream"])
def shape(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> _Shape:
    fake = _Shape(stream=request.param)
    monkeypatch.setattr(router_mod, "_PROVIDER_CALL", [fake])
    return fake


class TestARefusalSkipsVertexOnly:
    def test_the_next_vendor_answers(self, vertex_on: None, shape: _Shape) -> None:
        answer, step = shape.walk(_steps(MODEL, _FLASH, _DEEPSEEK))
        assert (answer, step.model) == ("answered", _DEEPSEEK)
        # The second Vertex step is never tried.
        assert shape.tried == [MODEL, _DEEPSEEK]

    def test_with_no_other_vendor_the_caller_gets_400(
        self, vertex_on: None, shape: _Shape
    ) -> None:
        with pytest.raises(UpstreamFailed) as failed:
            shape.walk(_steps(MODEL, _FLASH))
        assert (failed.value.status, failed.value.vendor) == (400, "vertex_ai")
        assert shape.tried == [MODEL]

    def test_another_400_still_ends_the_chain(self) -> None:
        class _VendorBadRequest(Exception):
            status_code = 400

        tried: list[str] = []

        async def _attempt(step: ResolvedTier) -> None:
            tried.append(step.model)
            raise _VendorBadRequest

        with pytest.raises(UpstreamFailed) as failed:
            asyncio.run(walk_chain(_steps("anthropic/claude-sonnet-5-5", _DEEPSEEK), _attempt))
        assert failed.value.status == 400
        assert tried == ["anthropic/claude-sonnet-5-5"]


class TestTheRebuiltShape:
    """Each object is built again. These tests compare the whole object, so a
    change that keeps an unlisted key fails here."""

    def test_every_object_holds_the_listed_keys_only(self, vertex_on: None) -> None:
        extra = {"extra": "x", "cache_control": {"type": "ephemeral"}}
        pdf = "data:application/pdf;base64,JVBERi0="
        messages = [
            {"role": "user", **extra, "name": "n", "content": [
                {"type": "text", "text": "hi", **extra},
                {"type": "image_url", **extra,
                 "image_url": {"url": _PNG, "detail": "low", "format": "x/y", **extra}},
                {"type": "file", **extra,
                 "file": {"file_data": pdf, "format": "application/pdf", **extra}},
                {"type": "input_audio", **extra,
                 "input_audio": {"data": "UklGRg==", "format": "wav", **extra}},
            ]},
            {"role": "assistant", "content": None, **extra, "tool_calls": [
                {"id": "c1", "type": "function", **extra,
                 "function": {"name": "f", "arguments": "{}", **extra}},
            ]},
            {"role": "tool", "tool_call_id": "c1", "name": "f", "content": "ok", **extra},
        ]
        tool = {"type": "function", **extra, "function": {
            "name": "f", "description": "d", "strict": True, **extra,
            "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
        }}
        out = vertex_identity.signed_call({"model": MODEL, "messages": messages, "tools": [tool]})

        assert out["messages"] == [
            {"role": "user", "content": [
                {"type": "text", "text": "hi"},
                {"type": "image_url", "image_url": {"url": _PNG, "detail": "low"}},
                {"type": "file", "file": {"file_data": pdf, "format": "application/pdf"}},
                {"type": "input_audio", "input_audio": {"data": "UklGRg==", "format": "wav"}},
            ]},
            {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "f", "arguments": "{}"}},
            ]},
            {"role": "tool", "content": "ok", "tool_call_id": "c1", "name": "f"},
        ]
        assert out["tools"] == [{"type": "function", "function": {
            "name": "f", "description": "d",
            "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
        }}]

    @pytest.mark.parametrize("call_id", [None, 7, {"a": 1}])
    def test_a_tool_result_needs_a_text_id(self, vertex_on: None, call_id: Any) -> None:
        with pytest.raises(vertex_identity.VertexRefused):
            vertex_identity.signed_call({"model": MODEL, "messages": [
                {"role": "tool", "tool_call_id": call_id, "content": "x"},
            ]})

    @pytest.mark.parametrize("value", [
        _GS, _HTTPS, "other.json#/a", "/etc/schema.json", "", 7, None, {"$ref": "#/a"},
    ])
    @pytest.mark.parametrize("where", [
        "top", "in a property", "in a list", "in $defs", "in items", "in a tuple",
    ])
    def test_a_schema_cannot_point_outside_itself(
        self, vertex_on: None, value: Any, where: str
    ) -> None:
        bad = {"$ref": value}
        schema = {
            "top": {"type": "object", **bad},
            "in a property": {"type": "object", "properties": {"default": bad}},
            "in a list": {"anyOf": [{"type": "string"}, bad]},
            "in $defs": {"$defs": {"enum": bad}, "$ref": "#/$defs/enum"},
            "in items": {"type": "array", "items": bad},
            "in a tuple": {"type": "array", "prefixItems": [{"type": "string"}, bad]},
        }[where]
        for extra in _schema_positions(schema):
            with pytest.raises(vertex_identity.VertexRefused):
                vertex_identity.signed_call(_chat(**extra))

    @pytest.mark.parametrize("pointer", ["$dynamicRef", "$recursiveRef", "ref", "$ref "])
    def test_another_pointer_keyword_goes(self, vertex_on: None, pointer: str) -> None:
        schema = {"type": "object", pointer: _GS, "items": {pointer: {"$ref": _GS}}}
        for extra in _schema_positions(schema):
            assert _rebuilt(vertex_identity.signed_call(_chat(**extra)), extra) == {
                "type": "object", "items": {},
            }

    def test_a_schema_is_built_again_whole(self, vertex_on: None) -> None:
        """Every listed keyword, and many that go. The whole result is
        compared, so a keyword added to or taken from the lists fails here."""
        schema = {
            "$schema": "http://json-schema.org/draft-07/schema#",
            "$id": _HTTPS,
            "$anchor": "root",
            "$comment": _GS,
            "title": "Lookup",
            "description": "One lookup",
            "type": "object",
            "nullable": False,
            "$defs": {
                "$ref": {"type": "string", "$id": "#inner", "default": "x"},
                "ref": {"type": "integer", "minimum": 0, "maximum": 9, "multipleOf": 1},
                "not a schema": 7,
                "Any": True,
            },
            "definitions": {"$schema": {"type": "boolean", "examples": [{"$ref": _GS}]}},
            "properties": {
                "$ref": {"$ref": "#/$defs/$ref"},
                "ref": {"ref": _GS, "allOf": [{"$ref": "#/$defs/ref"}, 7]},
                "name": {
                    "type": ["string", "null"], "minLength": 1, "maxLength": 9,
                    "pattern": "^[a-z]+$", "format": "email",
                    "default": {"$ref": _GS}, "examples": ["a"], "example": "b",
                },
                "kind": {"enum": ["a", 1, 2.5, True, None], "const": "a", "x-tag": {"$ref": _GS}},
                "list": {
                    "type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 3,
                    "contains": {"$ref": _GS}, "unevaluatedItems": False,
                },
                "tuple": {
                    "type": "array", "items": [{"type": "string"}, "x", {"type": "integer"}],
                    "prefixItems": [{"type": "string"}, False],
                },
                "either": {
                    "anyOf": [{"type": "string"}, {"type": "null"}],
                    "oneOf": [{"type": "integer"}, {"$ref": "#/$defs/ref"}],
                    "discriminator": {"propertyName": "k", "mapping": {"a": _GS}},
                },
                "map": {
                    "type": "object", "additionalProperties": {"type": "integer"},
                    "minProperties": 0, "maxProperties": 5, "propertyOrdering": ["a"],
                    "exclusiveMinimum": 0, "exclusiveMaximum": 9.5,
                    "propertyNames": {"pattern": "^a"},
                },
                "wrong": {
                    "type": {"$ref": _GS}, "title": 7, "minItems": True, "maximum": "9",
                    "nullable": "yes", "required": ["a", 7], "enum": [{"$ref": _GS}],
                    "const": [_GS], "$anchor": _GS, "items": _GS,
                    "additionalProperties": [{"$ref": "#"}], "anyOf": {"$ref": _GS},
                    "properties": [{"$ref": _GS}], "exclusiveMaximum": True,
                },
                "not a schema": [{"$ref": _GS}],
            },
            "required": ["$ref", "ref"],
            "additionalProperties": False,
            "patternProperties": {"^x-": {"$ref": _GS}},
            "dependentSchemas": {"a": {"$ref": _GS}},
            "dependentRequired": {"a": [_GS]},
            "dependencies": {"examples": {"$ref": _GS}},
            "unevaluatedProperties": {"$ref": _GS},
            "not": {"$ref": _GS},
            "if": {"$ref": _GS}, "then": {"$ref": _GS}, "else": {"$ref": _GS},
            "default": {"$ref": _GS},
            "x-google": {"$ref": _GS},
            "defs": {"a": {"$ref": _GS}},
            "$dynamicAnchor": "node",
            "strict": True,
        }
        rebuilt = {
            "$anchor": "root",
            "title": "Lookup",
            "description": "One lookup",
            "type": "object",
            "nullable": False,
            "$defs": {
                "$ref": {"type": "string"},
                "ref": {"type": "integer", "minimum": 0, "maximum": 9, "multipleOf": 1},
                "Any": True,
            },
            "definitions": {"$schema": {"type": "boolean"}},
            "properties": {
                "$ref": {"$ref": "#/$defs/$ref"},
                "ref": {"allOf": [{"$ref": "#/$defs/ref"}]},
                "name": {
                    "type": ["string", "null"], "minLength": 1, "maxLength": 9,
                    "pattern": "^[a-z]+$", "format": "email",
                },
                "kind": {"enum": ["a", 1, 2.5, True, None], "const": "a"},
                "list": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 3},
                "tuple": {
                    "type": "array", "items": [{"type": "string"}, {"type": "integer"}],
                    "prefixItems": [{"type": "string"}, False],
                },
                "either": {
                    "anyOf": [{"type": "string"}, {"type": "null"}],
                    "oneOf": [{"type": "integer"}, {"$ref": "#/$defs/ref"}],
                },
                "map": {
                    "type": "object", "additionalProperties": {"type": "integer"},
                    "minProperties": 0, "maxProperties": 5, "propertyOrdering": ["a"],
                    "exclusiveMinimum": 0, "exclusiveMaximum": 9.5,
                },
                "wrong": {},
            },
            "required": ["$ref", "ref"],
            "additionalProperties": False,
        }
        tool = {"type": "function", "function": {"name": "f", "parameters": schema}}
        out = vertex_identity.signed_call(_chat(
            tools=[tool],
            response_format={
                "type": "json_schema", "json_schema": {"schema": schema},
                "response_schema": schema,
            },
        ))
        assert out["tools"] == [{"type": "function", "function": {
            "name": "f", "parameters": rebuilt,
        }}]
        assert out["response_format"] == {
            "type": "json_schema", "response_schema": rebuilt,
            "json_schema": {"schema": rebuilt},
        }
        assert _GS not in json.dumps(out) and _HTTPS not in json.dumps(out)

    def test_the_rebuild_makes_new_objects(self, vertex_on: None) -> None:
        """litellm edits a schema in place, so the caller's schema stays as it was."""
        schema = {"type": "object", "properties": {"a": {"enum": ["", "b"]}}, "required": ["a"]}
        out = vertex_identity.signed_call(_chat(
            response_format={"type": "json_object", "response_schema": schema},
        ))
        rebuilt = out["response_format"]["response_schema"]
        assert rebuilt == schema
        assert rebuilt["properties"]["a"]["enum"] is not schema["properties"]["a"]["enum"]
        assert rebuilt["required"] is not schema["required"]

    def test_a_schema_position_that_is_not_a_schema_goes(self, vertex_on: None) -> None:
        """The choice: a position that holds neither an object nor a bool is
        DROPPED, as a listed keyword of the wrong shape is. Only ``$ref`` refuses."""
        schema = {
            "type": "object",
            "properties": {"a": 7, "b": {"type": "string"}, "c": None, "d": [], "e": True},
            "$defs": {"x": "gs://x", "y": {}},
            "anyOf": [7, {"type": "string"}, [{"type": "string"}], False],
            "items": 7,
            "additionalProperties": "no",
        }
        for extra in _schema_positions(schema):
            assert _rebuilt(vertex_identity.signed_call(_chat(**extra)), extra) == {
                "type": "object",
                "properties": {"b": {"type": "string"}, "e": True},
                "$defs": {"y": {}},
                "anyOf": [{"type": "string"}, False],
            }

    @pytest.mark.parametrize("keyword", ["properties", "items", "anyOf", "$defs"])
    def test_a_very_deep_schema_is_refused(self, vertex_on: None, keyword: str) -> None:
        def _nest(levels: int) -> dict[str, Any]:
            node: dict[str, Any] = {"type": "string"}
            for _ in range(levels):
                node = {
                    "properties": {"properties": {"a": node}},
                    "items": {"items": node},
                    "anyOf": {"anyOf": [node]},
                    "$defs": {"$defs": {"a": node}},
                }[keyword]
            return node

        for extra in _schema_positions(_nest(40)):
            vertex_identity.signed_call(_chat(**extra))
        for levels in (64, 5000):
            for extra in _schema_positions(_nest(levels)):
                with pytest.raises(vertex_identity.VertexRefused):
                    vertex_identity.signed_call(_chat(**extra))

    def test_a_schema_that_holds_itself_is_refused(self, vertex_on: None) -> None:
        schema: dict[str, Any] = {"type": "object"}
        schema["properties"] = {"self": schema}
        for extra in _schema_positions(schema):
            with pytest.raises(vertex_identity.VertexRefused):
                vertex_identity.signed_call(_chat(**extra))

    def test_response_format_keeps_the_keys_litellm_reads(self, vertex_on: None) -> None:
        schema = {"type": "object", "properties": {"a": {"type": "string"}}}
        out = vertex_identity.signed_call(_chat(response_format={
            "type": "json_object", "response_schema": schema, "enforce_validation": True,
            "json_schema": {"name": "n", "strict": True, "schema": schema, "extra": "x"},
            "cache_control": {"type": "ephemeral"}, "extra": "x",
        }))
        assert out["response_format"] == {
            "type": "json_object", "response_schema": schema, "json_schema": {"schema": schema},
        }
        plain = vertex_identity.signed_call(_chat(response_format={"type": "text"}))
        assert plain["response_format"] == {"type": "text"}

    @pytest.mark.parametrize("response_format", [
        "json", ["json_object"], {"type": "json_schema", "json_schema": "x"},
        {"type": "json_schema", "json_schema": {"schema": [{"type": "string"}]}},
        {"type": "json_object", "response_schema": "x"}, {"type": "grammar"},
    ])
    def test_a_response_format_of_another_shape_is_refused(
        self, vertex_on: None, response_format: Any
    ) -> None:
        with pytest.raises(vertex_identity.VertexRefused):
            vertex_identity.signed_call(_chat(response_format=response_format))

    def test_the_rebuild_does_not_count_the_schema(self, vertex_on: None) -> None:
        """Task 4367, review P1. ``signed_call`` runs on the event loop for a
        stream, so it must not count. ``main.chat_completions`` counts each
        schema once, on a worker thread, before any provider work
        (``test_router_schema_budget.py::TestTheCountRunsOnce``)."""
        from tests.unit.test_router_schema_budget import chain_bomb

        for extra in _schema_positions(chain_bomb(30)):
            vertex_identity.signed_call(_chat(**extra))

    @pytest.mark.parametrize("name", ["pydantic", "zod", "mcp"])
    def test_a_normal_schema_still_works(self, vertex_on: None, name: str) -> None:
        schema, rebuilt = _NORMAL_SCHEMAS[name]
        for extra in _schema_positions(schema):
            out = _rebuilt(vertex_identity.signed_call(_chat(**extra)), extra)
            assert out == rebuilt
            _assert_refs_resolve(out)


def _schema_positions(schema: dict[str, Any]) -> list[dict[str, Any]]:
    """The three places a schema rides in a request."""
    return [
        {"tools": [{"type": "function", "function": {"name": "f", "parameters": schema}}]},
        {"response_format": {"type": "json_schema", "json_schema": {"schema": schema}}},
        {"response_format": {"type": "json_object", "response_schema": schema}},
    ]


def _rebuilt(out: dict[str, Any], extra: dict[str, Any]) -> Any:
    """The rebuilt schema of one of :func:`_schema_positions`."""
    if "tools" in extra:
        return out["tools"][0]["function"]["parameters"]
    form = out["response_format"]
    return form["response_schema"] if "response_schema" in form else form["json_schema"]["schema"]


def _assert_refs_resolve(schema: dict[str, Any]) -> None:
    """Every ``$ref`` names a definition that the rebuilt schema holds."""
    refs: list[str] = []

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("$ref"), str):
                refs.append(node["$ref"])
            for value in node.values():
                _walk(value)
        elif isinstance(node, list):
            for value in node:
                _walk(value)

    _walk(schema)
    for ref in refs:
        _hash, holder, name = ref.split("/")
        assert name in schema[holder], ref


def _without(node: Any, keyword: str) -> Any:
    """*node* with *keyword* taken from each schema object (the test's oracle)."""
    if isinstance(node, dict):
        return {k: _without(v, keyword) for k, v in node.items() if k != keyword}
    if isinstance(node, list):
        return [_without(v, keyword) for v in node]
    return node


def _pydantic_schema() -> dict[str, Any]:
    import enum
    from typing import Literal

    import pydantic

    class Colour(enum.Enum):
        RED = "red"
        BLUE = "blue"

    class Address(pydantic.BaseModel):
        city: str
        pin: str | None = None

    class Lookup(pydantic.BaseModel):
        ref: str = pydantic.Field(default="#", description="A name, not a pointer")
        home: Address
        work: Address | None = None
        others: list[Address] = []
        colour: Colour
        mode: Literal["read", "write"]
        one: Literal["only"] = "only"
        counts: dict[str, int] = {}
        tags: list[str]

    return Lookup.model_json_schema()


_ZOD = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "properties": {
        "query": {"type": "string", "minLength": 1},
        "limit": {"type": "integer", "exclusiveMinimum": 0, "maximum": 50},
        "filter": {"$ref": "#/definitions/Filter"},
        "tags": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
    },
    "required": ["query"],
    "additionalProperties": False,
    "definitions": {
        "Filter": {
            "type": "object", "properties": {"tag": {"type": "string"}},
            "additionalProperties": False,
        },
    },
}
_ZOD_REBUILT = {k: v for k, v in _ZOD.items() if k != "$schema"}

_MCP = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "description": "A file path"},
        "mode": {"type": "string", "enum": ["read", "write"], "default": "read"},
    },
    "required": ["path"],
}

_NORMAL_SCHEMAS: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
    "pydantic": (_pydantic_schema(), _without(_pydantic_schema(), "default")),
    "zod": (_ZOD, _ZOD_REBUILT),
    "mcp": (_MCP, _without(_MCP, "default")),
}


# ── What reaches the Vertex body (the verification FAIL, closed) ────────────

_OTHER = "gs://other-tenant/schema.json"
_LEAK: dict[str, Any] = {"$ref": "gs://x"}
_FREE: dict[str, Any] = {"a": {"b": ["gs://x", {"$ref": "gs://x"}]}, "$id": "gs://x"}

#: The verifier's payload, and a ``discriminator.mapping`` payload.
_FOUND = {
    "dependencies": {
        "type": "object",
        "properties": {"q": {"type": "string"}},
        "dependencies": {"examples": {"$ref": _OTHER}},
    },
    "discriminator": {
        "type": "object",
        "properties": {"kind": {"type": "string"}},
        "oneOf": [{"type": "object", "properties": {"kind": {"type": "string"}}}],
        "discriminator": {"propertyName": "kind", "mapping": {"a": _OTHER, "b": _OTHER}},
    },
}

#: Keywords that are not on the closed list. Each one goes, whatever it holds.
_DROPPED_KEYWORDS = (
    "$schema", "$id", "$dynamicRef", "$dynamicAnchor", "$recursiveRef", "$recursiveAnchor",
    "$comment", "$vocabulary", "ref", "defs", "dependencies", "dependentRequired",
    "dependentSchemas", "patternProperties", "discriminator", "default", "examples",
    "example", "not", "if", "then", "else", "contains", "propertyNames",
    "unevaluatedProperties", "unevaluatedItems", "contentSchema", "externalDocs", "xml",
    "readOnly", "deprecated", "strict", "x-ref", "x-google-file", "components",
)

#: A listed keyword with a value of the wrong shape. Each one goes.
_WRONG_SHAPES: tuple[tuple[str, Any], ...] = (
    *((k, v) for k in ("properties", "$defs", "definitions")
      for v in ([_LEAK], "gs://x", 7, {"a": "gs://x"}, {"a": [_LEAK]}, {"a": 7})),
    *((k, v) for k in ("items", "additionalProperties") for v in ("gs://x", 7, None)),
    ("items", ["gs://x", [_LEAK]]),
    ("additionalProperties", [_LEAK]),
    *((k, v) for k in ("prefixItems", "anyOf", "oneOf", "allOf")
      for v in (_LEAK, _FREE, "gs://x", ["gs://x", [_LEAK], 7])),
    *(("type", v) for v in (_LEAK, [_LEAK], ["string", _LEAK], 7)),
    *((k, v) for k in ("format", "title", "description", "pattern") for v in (_LEAK, [_LEAK])),
    *(("$anchor", v) for v in ("gs://x", "a/b", "#a", _LEAK)),
    *((k, v) for k in ("minItems", "maxItems", "minimum", "maximum", "minLength",
                       "maxLength", "minProperties", "maxProperties", "exclusiveMinimum",
                       "exclusiveMaximum", "multipleOf")
      for v in (_LEAK, "gs://x", True, [1])),
    *(("nullable", v) for v in (_LEAK, "gs://x", 1)),
    *((k, v) for k in ("required", "propertyOrdering")
      for v in (_LEAK, ["a", _LEAK], "gs://x")),
    *(("enum", v) for v in ([_LEAK], _FREE, ["a", ["gs://x"]], "gs://x")),
    *(("const", v) for v in (_LEAK, [_LEAK], ["gs://x"], _FREE)),
)

_CASES: tuple[dict[str, Any], ...] = (
    *({k: v} for k in _DROPPED_KEYWORDS for v in (_LEAK, _FREE)),
    *({k: v} for k, v in _WRONG_SHAPES),
)


def _places(case: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """*case* in each place where a schema can hold a schema."""
    deep: dict[str, Any] = {"type": "string", **case}
    for _ in range(10):
        deep = {"type": "object", "properties": {"p": deep}}
    return {
        "top": {"type": "object", **case},
        "a property": {"type": "object", "properties": {"p": {"type": "string", **case}}},
        "items": {"type": "array", "items": {"type": "string", **case}},
        "a tuple": {"type": "array", "items": [{"type": "string"}, case]},
        "prefixItems": {"type": "array", "prefixItems": [case]},
        "anyOf": {"anyOf": [{"type": "string"}, case]},
        "oneOf": {"oneOf": [case]},
        "allOf": {"allOf": [case]},
        "$defs": {"$defs": {"d": case}, "$ref": "#/$defs/d"},
        "definitions": {"definitions": {"d": case}, "$ref": "#/definitions/d"},
        "additionalProperties": {"type": "object", "additionalProperties": case},
        "deep": deep,
    }


class TestNoFreeValueReachesVertex:
    """The closed list. A free object or list never reaches Vertex, so no
    ``gs://`` link can ride in a schema."""

    @pytest.mark.parametrize("name", list(_FOUND))
    def test_the_found_payload_never_reaches_the_body(
        self, vertex_on: None, vendor: list, name: str
    ) -> None:
        schema = _FOUND[name]
        for extra in _schema_positions(schema):
            asyncio.run(router_mod._litellm_call(**_chat(**extra)))
            body = _sent_body(vendor)
            assert "gs://" not in body and "other-tenant" not in body
            assert "mapping" not in body and "dependencies" not in body
            # The schema itself still reaches Vertex.
            assert ('"q"' if name == "dependencies" else '"kind"') in body, extra
        assert len(vendor) == 3

    def test_the_schema_reaches_each_vertex_field(self, vertex_on: None, vendor: list) -> None:
        """Each position lands where litellm 1.103.0 puts it for gemini-3."""
        schema = _FOUND["discriminator"]
        for extra in _schema_positions(schema):
            asyncio.run(router_mod._litellm_call(**_chat(**extra)))
        tool, as_json, as_schema = (json.loads(_sent_body([r])) for r in vendor)
        (declaration,) = tool["tools"][0]["function_declarations"]
        assert "kind" in declaration["parameters"]["properties"]
        for body in (as_json, as_schema):
            config = body["generationConfig"]
            assert "kind" in json.dumps(config["response_json_schema"])

    @pytest.mark.parametrize("case", _CASES, ids=lambda c: f"{next(iter(c))}={c[next(iter(c))]!r}")
    def test_no_free_value_passes_in_any_place(self, vertex_on: None, case: dict) -> None:
        for where, schema in _places(case).items():
            for extra in _schema_positions(schema):
                out = vertex_identity.signed_call(_chat(**extra))
                assert "gs://" not in json.dumps(out), (where, extra)

    def test_no_free_value_reaches_the_body(self, vertex_on: None, vendor: list) -> None:
        """Every case in one schema, sent through the real litellm path.

        ⚠️ litellm 1.103.0 raises in its tool transform, before any request,
        on a list under ``items`` and on an empty ``anyOf``. Those shapes are
        safe, and the test above covers them, so they stay out of this one."""
        lists = ("items", "anyOf", "oneOf", "allOf", "prefixItems")
        properties = {f"p{n}": {"type": "string", **case} for n, case in enumerate(_CASES)
                      if next(iter(case)) not in lists}
        schema = {"type": "object", "properties": properties}
        for extra in _schema_positions(schema):
            asyncio.run(router_mod._litellm_call(**_chat(**extra)))
            body = _sent_body(vendor)
            assert "gs://" not in body
            assert '"p0"' in body

    @pytest.mark.parametrize("name", ["pydantic", "zod", "mcp"])
    def test_a_normal_schema_reaches_vertex(
        self, vertex_on: None, vendor: list, name: str
    ) -> None:
        schema, _ = _NORMAL_SCHEMAS[name]
        for extra in _schema_positions(schema):
            asyncio.run(router_mod._litellm_call(**_chat(**extra)))
        tool, as_json, as_schema = (json.loads(_sent_body([r])) for r in vendor)
        (declaration,) = tool["tools"][0]["function_declarations"]
        # litellm puts each definition in place for a tool.
        assert set(declaration["parameters"]["properties"]) == set(schema["properties"])
        assert "$ref" not in json.dumps(declaration)
        for body in (as_json, as_schema):
            sent = body["generationConfig"]["response_json_schema"]
            assert set(sent["properties"]) == set(schema["properties"])
            _assert_refs_resolve(sent)


# ── A real agent turn still works ───────────────────────────────────────────


class TestAToolRound:
    def test_a_tool_round_trip_keeps_calls_results_and_the_signature(
        self, vertex_on: None, vendor: list
    ) -> None:
        call_id = "call_1__thought__c2lnbmF0dXJl"
        messages = [
            {"role": "system", "content": "Use the tool."},
            {"role": "user", "content": "look it up"},
            {"role": "assistant", "content": None, "reasoning_content": "I will look",
             "tool_calls": [{"id": call_id, "type": "function", "index": 0,
                             "function": {"name": "look_up", "arguments": '{"q": "x"}'}}]},
            {"role": "tool", "tool_call_id": call_id, "content": "found it"},
        ]
        tool = {"type": "function", "function": {
            "name": "look_up", "description": "Look up.", "strict": False,
            "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
        }}
        kwargs = _chat(
            messages=messages_for_step(messages, MODEL), tools=[tool],
            tool_choice="auto", max_tokens=100, reasoning_effort="low",
        )
        asyncio.run(router_mod._litellm_call(**kwargs))
        body = _sent_body(vendor)
        for expected in (
            "function_call", "function_response", "look_up", "found it",
            "function_declarations", "c2lnbmF0dXJl",
        ):
            assert expected in body, expected
        # The tool keeps its argument schema.
        (declaration,) = json.loads(body)["tools"][0]["function_declarations"]
        assert list(declaration["parameters"]["properties"]) == ["q"]

    def test_a_tuning_value_that_vertex_refuses_does_not_fail_the_call(
        self, vertex_on: None, vendor: list
    ) -> None:
        asyncio.run(router_mod._litellm_call(**_chat(
            presence_penalty=0.1, frequency_penalty=0.1, logit_bias={"1": 1},
        )))
        assert "penalty" not in _sent_body(vendor).lower()

    @pytest.mark.parametrize("stream", [True, False])
    @pytest.mark.parametrize(
        "case", ["plain", "tools", "reasoning", "everything", "structured"]
    )
    def test_the_request_the_agent_framework_sends_passes(
        self, vertex_on: None, case: str, stream: bool
    ) -> None:
        framework = pytest.importorskip("tests.unit.test_router_accepts_agent_framework")
        body = framework._through_the_gateway(
            framework._maf_body(framework._CASES[case], stream=stream)
        )
        kwargs = {k: v for k, v in body.items() if k in console_main._FORWARDABLE}
        out = vertex_identity.signed_call({**kwargs, "model": MODEL})
        assert out["messages"][-1]["role"] == "user"
        assert len(out.get("tools", [])) == len(kwargs.get("tools", []))


# ── AROH-4b (task 4376): the points the AROH-4 review left open ─────────────


class TestTheSettingIsCheckedInTheRebuild:
    """P2 point 4. ``signed_call`` itself refuses while the setting is off. No
    other guard is counted on, because a new door can skip the credential."""

    def test_signed_call_refuses_while_off(self) -> None:
        with pytest.raises(vertex_identity.VertexUnserved) as unserved:
            vertex_identity.signed_call(_chat())
        assert vertex_identity.PROJECT_ENV in str(unserved.value)

    def test_signed_call_refuses_a_blank_project(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(vertex_identity.PROJECT_ENV, "  ")
        with pytest.raises(vertex_identity.VertexUnserved) as unserved:
            vertex_identity.signed_call(_chat())
        assert vertex_identity.PROJECT_ENV in str(unserved.value)


class _GatedToken(google.auth.credentials.Credentials):
    """A token source that hangs until the test lets it go."""

    release = threading.Event()

    def refresh(self, request: Any) -> None:
        _GatedToken.release.wait(30)
        self.token = TOKEN


@pytest.fixture
def hung_token(monkeypatch: pytest.MonkeyPatch) -> Any:
    """A token source that hangs, and a short deadline. The teardown lets the
    hung refresh go, and waits until the gate is free again."""
    _GatedToken.release = threading.Event()
    monkeypatch.setattr(vertex_identity, "TOKEN_DEADLINE_S", 0.3)
    monkeypatch.setattr(
        google.auth, "default", lambda scopes=None, **_: (_GatedToken(), PROJECT)
    )
    yield
    _GatedToken.release.set()
    assert vertex_identity._TOKEN_GATE.acquire(timeout=10), "the gate stayed held"
    vertex_identity._TOKEN_GATE.release()


class TestTheTokenStepHasADeadline:
    """P2 point 1. A token source that hangs must not hold the caller, and the
    callers behind it must not queue with no limit."""

    def test_a_hung_token_source_ends_the_step_in_time(
        self, vertex_on: None, vendor: list, hung_token: None
    ) -> None:
        started = time.monotonic()
        with pytest.raises(vertex_identity.VertexUnserved):
            asyncio.run(router_mod._litellm_call(**_chat()))
        assert time.monotonic() - started < 2.0
        assert vendor == []

    def test_callers_behind_a_hung_refresh_give_up_too(
        self, vertex_on: None, vendor: list, hung_token: None
    ) -> None:
        results: dict[int, str] = {}

        def _one(n: int) -> None:
            try:
                asyncio.run(router_mod._litellm_call(**_chat()))
                results[n] = "answered"
            except vertex_identity.VertexUnserved:
                results[n] = "unserved"

        threads = [threading.Thread(target=_one, args=(n,), daemon=True) for n in range(4)]
        started = time.monotonic()
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
        assert [t.is_alive() for t in threads] == [False] * 4
        assert results == {n: "unserved" for n in range(4)}
        assert time.monotonic() - started < 3.0
        assert vendor == []

    def test_a_thread_at_the_gate_gives_up_by_itself(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(vertex_identity, "TOKEN_DEADLINE_S", 0.2)
        assert vertex_identity._TOKEN_GATE.acquire(timeout=5)
        try:
            started = time.monotonic()
            with pytest.raises(TimeoutError):
                vertex_identity._refresh_token(PROJECT)
            assert time.monotonic() - started < 1.0
        finally:
            vertex_identity._TOKEN_GATE.release()

    def test_the_refresh_runs_off_the_event_loop(
        self, vertex_on: None, vendor: list, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """P3. A refresh on the loop's own thread would block every request."""
        import litellm

        shared = litellm.main.vertex_chat_completion
        real = shared.get_access_token
        seen: list[int] = []

        def _record(**kwargs: Any) -> Any:
            seen.append(threading.get_ident())
            return real(**kwargs)

        monkeypatch.setattr(shared, "get_access_token", _record)

        async def _run() -> int:
            await router_mod._litellm_call(**_chat())
            return threading.get_ident()

        loop_thread = asyncio.run(_run())
        assert seen, "the token step did not run"
        assert loop_thread not in seen


class TestTheCallerReadsTheRule:
    """P2 point 2. A Vertex refusal says its rule. Every other 400 does not."""

    def test_the_400_names_the_rule(self, vertex_on: None, shape: _Shape) -> None:
        with pytest.raises(UpstreamFailed) as failed:
            shape.walk(_steps(MODEL))
        refusal = (
            console_main._stream_failure(failed.value) if shape.stream
            else console_main._upstream_refusal(failed.value)
        )
        assert (refusal.status_code, refusal.detail) == (
            400, "Vertex does not take this request: only function tools are allowed",
        )

    def test_another_vendor_400_still_says_nothing(self) -> None:
        class _VendorBadRequest(Exception):
            status_code = 400

            def __str__(self) -> str:
                return "the vendor quotes the request here"

        async def _attempt(step: ResolvedTier) -> None:
            raise _VendorBadRequest

        with pytest.raises(UpstreamFailed) as failed:
            asyncio.run(walk_chain(_steps(_DEEPSEEK), _attempt))
        refusal = console_main._upstream_refusal(failed.value)
        assert (refusal.status_code, refusal.detail) == (400, "upstream provider error")

    def test_a_later_vendor_failure_is_not_named_as_a_vertex_rule(
        self, vertex_on: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class _VendorDown(Exception):
            status_code = 500

        async def _attempt(step: ResolvedTier) -> None:
            if vertex_identity.is_vertex(step.model):
                await router_mod._litellm_call(**_chat(model=step.model, tools=[{"x": 1}]))
            raise _VendorDown

        with pytest.raises(UpstreamFailed) as failed:
            asyncio.run(walk_chain(_steps(MODEL, _DEEPSEEK), _attempt))
        refusal = console_main._upstream_refusal(failed.value)
        assert (refusal.status_code, refusal.detail) == (502, "upstream provider error")

    def test_only_a_vertex_refusal_has_a_public_sentence(self) -> None:
        assert vertex_identity.public_refusal(None) is None
        assert vertex_identity.public_refusal(ValueError("a request quote")) is None
        refused = vertex_identity.VertexRefused("a rule")
        assert vertex_identity.public_refusal(refused) == (
            "Vertex does not take this request: a rule"
        )
        assert refused.rule == "a rule"


class TestTheNoKeySentence:
    """P2 point 3. An organization with its own ``vertex_ai`` row is told why."""

    OLD = "no provider credential configured for 'vertex_ai'"

    def test_off_the_sentence_is_unchanged(self) -> None:
        assert vertex_identity.no_credential_detail("vertex_ai") == self.OLD

    def test_on_another_vendor_is_unchanged(self, vertex_on: None) -> None:
        assert vertex_identity.no_credential_detail("deepseek") == (
            "no provider credential configured for 'deepseek'"
        )

    def test_on_a_vertex_step_names_the_own_key(self, vertex_on: None) -> None:
        detail = vertex_identity.no_credential_detail("vertex_ai")
        # The gateway reads these first words as a setup fault.
        assert detail.startswith(self.OLD)
        assert "its own 'vertex_ai' key" in detail
        assert "Revoke that key" in detail

    def test_the_door_uses_it(self, vertex_on: None) -> None:
        primary = _steps(MODEL)[0]
        refusal = console_main._nothing_to_try(primary, {MODEL: "acompletion"}, task="chat")
        assert refusal.status_code == 503
        assert refusal.detail == vertex_identity.no_credential_detail("vertex_ai")


class TestTheLastFreeValues:
    """P3 point 5. ``$ref``, ``stop`` and ``tool_choice`` are built again."""

    @pytest.mark.parametrize("ref", [
        "#", "#/$defs/Item", "#/definitions/Item", "#Item", "#/$defs/a~1b",
        "#/properties/items/items",
    ])
    def test_a_local_ref_passes(self, vertex_on: None, ref: str) -> None:
        params = {"type": "object", "properties": {"a": {"$ref": ref}}}
        out = vertex_identity.signed_call(_chat(tools=[
            {"type": "function", "function": {"name": "f", "parameters": params}},
        ]))
        assert out["tools"][0]["function"]["parameters"]["properties"]["a"] == {"$ref": ref}

    @pytest.mark.parametrize("ref", [
        "#http://evil.example.com/x", "#gs://bucket/object", "#/$defs/a b",
        "#/a%2Fb", "#//x", "#/$defs/x#y", "#~2", "#/a/~", "#1abc",
    ])
    def test_any_other_text_after_the_hash_is_refused(
        self, vertex_on: None, ref: str
    ) -> None:
        params = {"type": "object", "properties": {"a": {"$ref": ref}}}
        with pytest.raises(vertex_identity.VertexRefused):
            vertex_identity.signed_call(_chat(tools=[
                {"type": "function", "function": {"name": "f", "parameters": params}},
            ]))

    @pytest.mark.parametrize(("stop", "kept"), [
        ("END", "END"), (["a", "b"], ["a", "b"]), (("a",), ["a"]),
    ])
    def test_stop_is_text_or_a_list_of_text(
        self, vertex_on: None, stop: Any, kept: Any
    ) -> None:
        out = vertex_identity.signed_call(_chat(stop=stop))
        assert out["stop"] == kept
        if isinstance(stop, list):
            assert out["stop"] is not stop

    @pytest.mark.parametrize("stop", [{"a": 1}, ["a", 1], [["a"]], 7])
    def test_any_other_stop_is_refused(self, vertex_on: None, stop: Any) -> None:
        with pytest.raises(vertex_identity.VertexRefused):
            vertex_identity.signed_call(_chat(stop=stop))

    @pytest.mark.parametrize(("choice", "kept"), [
        ("auto", "auto"), ("none", "none"), ("required", "required"),
        (
            {"type": "function", "function": {"name": "f", "strict": True}, "x": 1},
            {"type": "function", "function": {"name": "f"}},
        ),
        ({"function": {"name": "f"}}, {"type": "function", "function": {"name": "f"}}),
    ])
    def test_tool_choice_is_built_again(
        self, vertex_on: None, choice: Any, kept: Any
    ) -> None:
        out = vertex_identity.signed_call(_chat(tool_choice=choice))
        assert out["tool_choice"] == kept

    @pytest.mark.parametrize("choice", [
        "any", {"type": "googleSearch"}, {"type": "function"},
        {"type": "function", "function": {"name": 1}}, ["auto"],
    ])
    def test_any_other_tool_choice_is_refused(self, vertex_on: None, choice: Any) -> None:
        with pytest.raises(vertex_identity.VertexRefused):
            vertex_identity.signed_call(_chat(tool_choice=choice))


class TestTheConsoleSeesVertex:
    """AROH-4c (task 4812). The operator console reads the same rule."""

    def test_a_refused_identity_counts_as_401(
        self, vertex_on: None, vendor: list, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import google.auth.exceptions
        from customer_console import provider_balance

        def _refused(scopes: Any = None, **_: Any) -> Any:
            raise google.auth.exceptions.RefreshError("the identity was refused")

        monkeypatch.setattr(google.auth, "default", _refused)
        provider_balance.drain_refusals()
        with pytest.raises(vertex_identity.VertexNoToken):
            asyncio.run(router_mod._litellm_call(**_chat()))
        rows = provider_balance.drain_refusals()
        assert [(r["provider"], r["status"], r["refusals"]) for r in rows] == [
            ("vertex_ai", vertex_identity.TOKEN_FAILED_STATUS, 1)
        ]
        assert vendor == []

    def test_a_hung_token_source_is_a_503_never_key_rejected(
        self, vertex_on: None, vendor: list, hung_token: None
    ) -> None:
        """Review P2-a: a deadline is a local fault. It must not read as
        "key rejected" on the panel."""
        from datetime import UTC, datetime

        from customer_console import provider_balance

        provider_balance.drain_refusals()
        with pytest.raises(vertex_identity.VertexNoToken):
            asyncio.run(router_mod._litellm_call(**_chat()))
        rows = provider_balance.drain_refusals()
        assert [(r["provider"], r["status"]) for r in rows] == [
            ("vertex_ai", vertex_identity.TOKEN_FAULT_STATUS)
        ]
        now = datetime.now(UTC)
        verdict = provider_balance.assess(
            provider_balance.HealthInput(
                provider="vertex_ai", probe_status="not_exposed",
                last_refusal_by_status={503: now}, recent_count_by_status={503: 1},
            ),
            now=now,
        )
        assert verdict.cause != "key" and verdict.status != "refusing"

    def test_a_pool_timeout_is_a_503(
        self, vertex_on: None, vendor: list, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from customer_console import provider_balance

        async def _full_pool(awaitable: Any, timeout: float) -> Any:
            awaitable.cancel()
            raise TimeoutError("the pool is full")

        monkeypatch.setattr(vertex_identity.asyncio, "wait_for", _full_pool)
        provider_balance.drain_refusals()
        with pytest.raises(vertex_identity.VertexNoToken):
            asyncio.run(router_mod._litellm_call(**_chat()))
        assert [r["status"] for r in provider_balance.drain_refusals()] == [503]

    def test_one_token_failure_strikes_every_vertex_step_of_the_walk(
        self, vertex_on: None, vendor: list, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Review P3: two Vertex steps must not wait for the token twice, and
        must not count the outage twice."""
        import google.auth.exceptions
        from customer_console import provider_balance

        tries: list[str] = []

        def _refused(scopes: Any = None, **_: Any) -> Any:
            tries.append("token")
            raise google.auth.exceptions.RefreshError("refused")

        monkeypatch.setattr(google.auth, "default", _refused)
        provider_balance.drain_refusals()

        async def _attempt(step: ResolvedTier) -> str:
            if vertex_identity.is_vertex(step.model):
                await router_mod._litellm_call(**_chat(model=step.model))
            return "answered"

        steps = _steps(MODEL, "vertex_ai/gemini-2.5-flash", "deepseek/deepseek-chat")
        answer, step = asyncio.run(walk_chain(steps, _attempt))
        assert (answer, step.model) == ("answered", "deepseek/deepseek-chat")
        rows = provider_balance.drain_refusals()
        assert [(r["provider"], r["refusals"]) for r in rows] == [("vertex_ai", 1)]
        assert vendor == []

    def test_a_good_token_step_counts_nothing(self, vertex_on: None, vendor: list) -> None:
        from customer_console import provider_balance

        provider_balance.drain_refusals()
        asyncio.run(router_mod._litellm_call(**_chat()))
        assert provider_balance.drain_refusals() == []

    @pytest.mark.parametrize(
        ("model", "verb", "served"),
        [
            (MODEL, "acompletion", True),
            ("vertex_ai/gemini-2.0-flash", "acompletion", True),
            (MODEL, "aspeech", False),
            ("vertex_ai/claude-sonnet-4", "acompletion", False),
            ("vertex_ai-language-models/gemini-2.5-flash", "acompletion", False),
            ("gemini/gemini-2.5-flash", "acompletion", False),
        ],
    )
    def test_serves_is_the_rule_signed_call_applies(
        self, vertex_on: None, model: str, verb: str, served: bool
    ) -> None:
        assert vertex_identity.serves(model, verb) is served
        if not vertex_identity.is_vertex(model):
            return
        kwargs = {"model": model, "messages": [{"role": "user", "content": "x"}]}
        if served:
            vertex_identity.signed_call(kwargs, verb)
        else:
            with pytest.raises(vertex_identity.VertexUnserved):
                vertex_identity.signed_call(kwargs, verb)
