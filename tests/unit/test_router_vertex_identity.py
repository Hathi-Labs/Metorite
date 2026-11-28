"""AROH-4 (task 4241): Gemini on Vertex, signed with the machine's identity.

The token source is FAKE and no call leaves the process. The tests patch
``google.auth.default`` and the HTTP post of litellm, so the real litellm
Vertex path builds the URL and the ``Authorization`` header.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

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
    def __init__(self) -> None:
        self.reads = 0

    def execute(self, *args: Any, **kwargs: Any) -> Any:
        self.reads += 1

        class _Result:
            def first(self) -> None:
                return None

        return _Result()


@pytest.fixture(autouse=True)
def _no_ambient_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        vertex_identity.PROJECT_ENV, vertex_identity.LOCATION_ENV,
        "VERTEXAI_PROJECT", "VERTEXAI_LOCATION", "VERTEXAI_CREDENTIALS",
        "VERTEXAI_API_BASE", "VERTEX_CREDENTIALS", "VERTEX_API_BASE",
        "GOOGLE_APPLICATION_CREDENTIALS",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def vertex_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(vertex_identity.PROJECT_ENV, PROJECT)


@pytest.fixture
def vendor(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The fake token source and the fake Vertex. Returns the requests sent."""
    import litellm
    from litellm.llms.custom_httpx.http_handler import AsyncHTTPHandler

    monkeypatch.setattr(
        google.auth, "default", lambda scopes=None, **_: (_FakeToken(), "not-this-project")
    )
    # litellm caches a token for each project on one shared object.
    litellm.main.vertex_chat_completion._credentials_project_mapping.clear()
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
    litellm.main.vertex_chat_completion._credentials_project_mapping.clear()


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

    def test_a_refusal_stops_the_chain_with_400(self, vertex_on: None) -> None:
        steps = [
            ResolvedTier(tier="tier-fast", model=MODEL, task="chat", rank=1),
            ResolvedTier(tier="tier-fast", model="deepseek/deepseek-chat", task="chat", rank=2),
        ]
        tried: list[str] = []

        async def _attempt(step: ResolvedTier) -> None:
            tried.append(step.model)
            vertex_identity.signed_call(_chat(tools=[{"googleSearch": {}}]))

        with pytest.raises(UpstreamFailed) as failed:
            asyncio.run(walk_chain(steps, _attempt))
        assert failed.value.status == 400
        assert tried == [MODEL]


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

    @pytest.mark.parametrize("pointer", ["$ref", "$dynamicRef", "$id", "ref"])
    def test_a_schema_cannot_point_outside_itself(
        self, vertex_on: None, pointer: str
    ) -> None:
        schema = {"type": "object", "properties": {"default": {pointer: _GS}}}
        response_format = {"type": "json_schema", "json_schema": {"schema": schema}}
        tool = {"type": "function", "function": {"name": "f", "parameters": schema}}
        for extra in ({"response_format": response_format}, {"tools": [tool]}):
            with pytest.raises(vertex_identity.VertexRefused):
                vertex_identity.signed_call(_chat(**extra))

    def test_a_schema_that_points_inside_itself_passes(self, vertex_on: None) -> None:
        schema = {
            "$schema": "http://json-schema.org/draft-07/schema#",
            "$defs": {"a": {"type": "string"}},
            "properties": {"ref": {"type": "string"}, "x": {"$ref": "#/$defs/a"}},
        }
        vertex_identity.signed_call(_chat(
            response_format={"type": "json_schema", "json_schema": {"schema": schema}},
        ))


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
