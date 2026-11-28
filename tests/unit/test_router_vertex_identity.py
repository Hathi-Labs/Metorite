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
        "VERTEXAI_API_BASE",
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
        with pytest.raises(vertex_identity.VertexOff):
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

    def test_no_key_no_base_and_no_key_file_reach_litellm(self, vertex_on: None) -> None:
        out = vertex_identity.signed_call(_chat(
            api_key="secret", api_base="https://x", vertex_credentials="/etc/key.json",
        ))
        assert not {"api_key", "api_base", "vertex_credentials"} & set(out)
        assert (out["vertex_project"], out["vertex_location"]) == (PROJECT, "global")

    def test_a_vertex_id_with_no_prefix_is_still_vertex(self) -> None:
        assert vertex_identity.is_vertex("gemini-3.1-pro-preview")
        assert not vertex_identity.is_vertex("gemini/gemini-3.6-flash")
        assert not vertex_identity.is_vertex("anthropic/claude-sonnet-5-5")


# ── What the shared identity must not read ──────────────────────────────────


def _user(*parts: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"role": "user", "content": list(parts)}]


_GS = "gs://another-tenant/secret.pdf"


class TestRefusals:
    @pytest.mark.parametrize("messages", [
        _user({"type": "image_url", "image_url": {"url": _GS}}),
        _user({"type": "image_url", "image_url": _GS}),
        _user({"type": "file", "file": {"file_id": _GS}}),
        _user({"type": "file", "file": {"file_data": _GS.upper()}}),
        _user({"type": "input_audio", "input_audio": {"data": _GS, "format": "wav"}}),
        [{"role": "assistant", "content": "x", "images": [{"image_url": {"url": _GS}}]}],
        [{"role": "tool", "tool_call_id": "1",
          "content": [{"type": "image_url", "image_url": {"url": _GS}}]}],
    ])
    def test_a_cloud_storage_link_is_refused(
        self, vertex_on: None, vendor: list, messages: list
    ) -> None:
        with pytest.raises(vertex_identity.VertexRefused) as refused:
            asyncio.run(router_mod._litellm_call(model=MODEL, messages=messages))
        assert "another-tenant" not in str(refused.value)
        assert vendor == []

    def test_text_about_cloud_storage_passes(self, vertex_on: None) -> None:
        messages = [
            {"role": "system", "content": f"Our bucket is {_GS}."},
            *_user({"type": "text", "text": f"Explain {_GS}"}),
        ]
        vertex_identity.signed_call({"model": MODEL, "messages": messages})

    def test_an_inline_picture_passes(self, vertex_on: None) -> None:
        part = {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}}
        vertex_identity.signed_call({"model": MODEL, "messages": _user(part)})

    @pytest.mark.parametrize("tool", [
        {"googleSearch": {}},
        {"type": "web_search"},
        {"type": "computer_use"},
        {"urlContext": {}},
        {"enterpriseWebSearch": {}},
        {"retrieval": {"vertexRagStore": {}}},
        {"codeExecution": {}},
    ])
    def test_a_vertex_built_in_tool_is_refused(self, vertex_on: None, tool: dict) -> None:
        with pytest.raises(vertex_identity.VertexRefused):
            vertex_identity.signed_call(_chat(tools=[tool]))

    def test_a_function_tool_passes_and_reaches_vertex(
        self, vertex_on: None, vendor: list
    ) -> None:
        tool = {"type": "function", "function": {
            "name": "googleSearch", "description": "ours",
            "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
        }}
        asyncio.run(router_mod._litellm_call(**_chat(tools=[tool])))
        body = vendor[0]["body"]
        body = json.loads(body) if isinstance(body, (str, bytes)) else body
        assert [list(t) for t in body["tools"]] == [["function_declarations"]]

    @pytest.mark.parametrize(("model", "inputs"), [
        ("vertex_ai/gemini-embedding-2", [_GS]),
        ("vertex_ai/gemini-embedding-2", ["a text", f"  {_GS}"]),
        ("vertex_ai/multimodalembedding@001", [f"see {_GS}"]),
    ])
    def test_an_embedding_input_cannot_name_an_object(
        self, vertex_on: None, model: str, inputs: list
    ) -> None:
        with pytest.raises(vertex_identity.VertexRefused):
            vertex_identity.signed_call({"model": model, "input": inputs})

    def test_a_text_embedding_may_mention_a_link(self, vertex_on: None) -> None:
        vertex_identity.signed_call(
            {"model": "vertex_ai/text-embedding-005", "input": [f"see {_GS}"]}
        )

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
