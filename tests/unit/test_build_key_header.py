"""STU-J3b-2a: the build key ``X-CC-Build`` on its way to the Console.

Spec: ``project-docs/specs/ai_studio_rows/J3b.md``, "J3b-2", decisions 1 to 4
and the Fences (R7) list (task 1201). Hermetic: no database and no model call.

A chat build has many turns, so it has many run ids. The build key joins the
turns of one build, so the Console can stop the build at 500 credits. The
Console parses the key and sums the build (``customer_console.credits`` and
``store.build_spend``, fenced by ``test_customer_console_credits.py`` and, on a
real Postgres, ``test_customer_console_sql.py`` and
``test_customer_console_router.py``). This file fences the parts in front of it:

1. ``acb_llm.attribution.build_key``: the bound tenant and the thread id give
   the key, on the server. ``build_scope`` stamps each request in its block.
2. ``executor._open_build_scope``: only a Studio turn of an open member binds
   a key, and only the executor binds the scope.
3. ``routed.run_attribution`` and ``acb_llm.decide``: the in-process path.
4. ``acb_auth.console_resolve`` and ``gateway.routes.v1_compat``: the raw value
   crosses each hop. Only ``None`` omits it.

**Mutation (R7)**, run by hand on 2026-12-02:

* The executor derives the key from the request body (the call passes
  ``event_payload.get("thread_id")`` in place of ``_caller_thread_id``):
  ``test_the_key_is_derived_on_the_server_never_from_the_request`` goes red.

Run::

    uv run pytest tests/unit/test_build_key_header.py -q -p no:cacheprovider
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import inspect
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("gateway.routes", reason="gateway not installed")

from acb_auth import console_resolve
from acb_common.db import bind_tenant, release_tenant
from acb_common.settings import get_settings
from acb_llm import attribution
from acb_llm.attribution import BUILD, attribution_headers, build_key, build_scope
from gateway.routes import v1_compat

_ROOT = Path(__file__).resolve().parents[2]

CONSOLE_URL = "https://console.invalid"
ORG_KEY = "cc_live_buildfixture_notarealsecret"
PAYLOAD = {"model": "tier-balanced", "messages": [{"role": "user", "content": "hi"}]}
OK = {"choices": [{"message": {"role": "assistant", "content": "hi"}}]}
ORG_A = "11111111-1111-1111-1111-111111111111"
ORG_B = "22222222-2222-2222-2222-222222222222"
KEY = "b-" + "0123456789abcdef" * 2
_KEY_RE = re.compile(r"b-[0-9a-f]{32}")


@contextlib.contextmanager
def _tenant(org: str | None):
    token = bind_tenant(org) if org else None
    try:
        yield
    finally:
        if token is not None:
            release_tenant(token)


# ── The name ────────────────────────────────────────────────────────────────


def test_the_two_packages_spell_the_header_one_way() -> None:
    assert BUILD == console_resolve.BUILD_HEADER == "X-CC-Build"


# ── 1. The key ──────────────────────────────────────────────────────────────


def test_the_key_is_the_hash_of_the_bound_tenant_and_the_thread() -> None:
    with _tenant(ORG_A):
        key = build_key("thread-1")
    want = "b-" + hashlib.sha256(f"{ORG_A}\x1fthread-1".encode()).hexdigest()[:32]
    assert key == want
    assert _KEY_RE.fullmatch(key)
    # The key never names the session.
    assert "thread-1" not in key


def test_the_same_pair_gives_the_same_key_and_each_change_a_new_one() -> None:
    with _tenant(ORG_A):
        first, again, other_session = (
            build_key("thread-1"), build_key("thread-1"), build_key("thread-2"))
    with _tenant(ORG_B):
        other_org = build_key("thread-1")
    # Two turns of one session share the key. A second session does not.
    assert first == again
    assert other_session != first
    # Two orgs never share a key.
    assert other_org != first


def test_no_tenant_or_no_thread_gives_no_key() -> None:
    with _tenant(None):
        assert build_key("thread-1") is None
    with _tenant(ORG_A):
        assert build_key(None) is None
        assert build_key("  ") is None


def test_the_key_takes_no_org_argument() -> None:
    """R5: the org is the BOUND tenant, so no caller can choose it."""
    assert list(inspect.signature(build_key).parameters) == ["thread_id"]


def test_each_key_parses_at_the_console() -> None:
    from customer_console.credits import parse_build_id

    with _tenant(ORG_A):
        key = build_key("a thread with spaces and ünïcode")
    assert parse_build_id(key) == key


# ── 1b. The scope ───────────────────────────────────────────────────────────


def test_no_scope_sends_no_header() -> None:
    out = attribution_headers({"user": "dana@acme.com", "run_id": "run-7", "app": "chat"})
    assert BUILD not in out
    assert BUILD not in attribution_headers()


def test_the_scope_stamps_each_request_and_ends_with_the_block() -> None:
    async def go() -> list[str | None]:
        seen: list[str | None] = []
        with build_scope(KEY) as key:
            assert key == KEY
            assert attribution_headers({"run_id": "r"})[BUILD] == KEY
            request = httpx.Request("POST", "https://gw.invalid/v1/chat/completions")
            await attribution._stamp(request)
            seen.append(request.headers.get(BUILD))

            async def child() -> str | None:
                return attribution_headers().get(BUILD)

            seen.append(await asyncio.create_task(child()))
            seen.append(await asyncio.to_thread(lambda: attribution_headers().get(BUILD)))
        after = httpx.Request("POST", "https://gw.invalid/v1/chat/completions")
        await attribution._stamp(after)
        seen.append(after.headers.get(BUILD))
        return seen

    assert asyncio.run(go()) == [KEY, KEY, KEY, None]


def test_a_scope_of_none_binds_nothing() -> None:
    with build_scope(None):
        assert BUILD not in attribution_headers()


def test_a_copilot_provider_gets_the_key_of_its_session() -> None:
    with build_scope(KEY):
        stamped = attribution.attributed_copilot_provider(
            {"type": "openai", "headers": {BUILD: "stale"}})
    assert stamped is not None
    assert stamped["headers"][BUILD] == KEY
    # Outside the scope, a stale key does not leak into the next session.
    plain = attribution.attributed_copilot_provider(
        {"type": "openai", "headers": {BUILD: "stale"}})
    assert plain is not None and BUILD not in plain["headers"]


#: The ONE module that may bind the scope. A second binder could stamp a
#: key that the executor did not derive.
_BINDERS = {"apps/services/orchestrator/orchestrator/executor.py"}
_DEFINER = "packages/acb_llm/acb_llm/attribution.py"
_CALL = re.compile(r"\bbuild_scope\(")


def test_only_the_executor_binds_the_build_scope() -> None:
    found: set[str] = set()
    for base in ("apps", "packages"):
        for path in (_ROOT / base).rglob("*.py"):
            if "node_modules" in path.parts or ".venv" in path.parts:
                continue
            rel = path.relative_to(_ROOT).as_posix()
            if rel == _DEFINER:
                continue
            if _CALL.search(path.read_text(encoding="utf-8", errors="replace")):
                found.add(rel)
    assert found == _BINDERS


# ── 2. The executor opens the scope for a Studio turn only ──────────────────


def _pack(*slugs: str) -> Any:
    return SimpleNamespace(record=SimpleNamespace(slugs=tuple(slugs)))


@pytest.fixture
def studio(monkeypatch):
    """The studio gate, open for a member who holds ``feature:studio``."""
    from orchestrator import _tool_injection as ti
    from orchestrator import in_app_path as iap

    state = {"org_open": True, "features": frozenset({"studio", "chat"})}

    async def _read() -> frozenset[str] | None:
        return state["features"]

    monkeypatch.setattr(ti, "_studio_open", lambda: state["org_open"])
    monkeypatch.setattr(iap, "member_features", _read)
    return state


def _turn(pack: Any, thread: str | None, *, delegated: bool = False,
          org: str | None = ORG_A) -> tuple[str | None, str | None, str | None]:
    """One turn: the key that it bound, the header in the turn, the header after."""
    from orchestrator import executor

    async def go() -> tuple[str | None, str | None, str | None]:
        with _tenant(org):
            stack = contextlib.ExitStack()
            try:
                key = await executor._open_build_scope(
                    stack, pack, thread, delegated=delegated)
                inside = attribution_headers().get(BUILD)
            finally:
                stack.close()
            return key, inside, attribution_headers().get(BUILD)

    return asyncio.run(go())


def test_a_studio_turn_sends_the_key(studio) -> None:
    key, inside, after = _turn(_pack("studio", "projects"), "thread-1")
    with _tenant(ORG_A):
        assert key == inside == build_key("thread-1")
    # A second run on the same task carries no key.
    assert after is None


def test_a_chat_turn_without_the_studio_pack_sends_no_key(studio) -> None:
    assert _turn(_pack("projects"), "thread-1") == (None, None, None)
    assert _turn(None, "thread-1") == (None, None, None)


def test_an_org_not_on_STUDIO_ORGS_sends_no_key(studio) -> None:
    studio["org_open"] = False
    assert _turn(_pack("studio"), "thread-1") == (None, None, None)


def test_a_member_without_feature_studio_sends_no_key(studio) -> None:
    studio["features"] = frozenset({"chat"})
    assert _turn(_pack("studio"), "thread-1") == (None, None, None)
    studio["features"] = None
    assert _turn(_pack("studio"), "thread-1") == (None, None, None)


def test_a_delegated_run_or_a_batch_run_binds_no_key(studio) -> None:
    assert _turn(_pack("studio"), "thread-1", delegated=True) == (None, None, None)
    assert _turn(_pack("studio"), None) == (None, None, None)
    assert _turn(_pack("studio"), "thread-1", org=None) == (None, None, None)


def test_two_turns_of_one_session_share_the_key(studio) -> None:
    first = _turn(_pack("studio"), "thread-1")[0]
    second = _turn(_pack("studio"), "thread-1")[0]
    other = _turn(_pack("studio"), "thread-2")[0]
    assert first and first == second
    assert other and other != first


def test_the_key_is_derived_on_the_server_never_from_the_request() -> None:
    """R5. The stream path passes the thread id that the chat route checked
    (``_caller_thread_id``), and the helper reads no payload. The key comes
    from ``build_key``, which reads the bound tenant."""
    from orchestrator import executor

    src = inspect.getsource(executor.run_agent_stream)
    calls = re.findall(r"await _open_build_scope\((.*?)\)\n", src, flags=re.S)
    assert len(calls) == 1, calls
    assert "_caller_thread_id" in calls[0]
    assert "payload" not in calls[0]
    assert "_caller_thread_id = thread_id" in src
    helper = inspect.getsource(executor._open_build_scope)
    assert "payload" not in helper.split('"""')[-1]
    assert "build_key(caller_thread_id)" in helper


# ── 3. The in-process path: `run_attribution` and `acb_llm.decide` ──────────


def test_run_attribution_adds_the_key_only_inside_the_scope() -> None:
    from acb_llm.routed import run_attribution

    assert "build_id" not in run_attribution()
    with build_scope(KEY):
        assert run_attribution()["build_id"] == KEY
    assert "build_id" not in run_attribution()


class _Console:
    """A Console Router behind MockTransport. It records each request."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path.endswith("/v1/decide"):
            return httpx.Response(200, json={
                "tier": "tier-decide",
                "answers": {"urgent": {"type": "boolean", "probability": 0.9}}})
        if request.headers.get("accept") == "text/event-stream" or b'"stream"' in request.content:
            frames = b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n'
            return httpx.Response(200, stream=httpx.ByteStream(frames),
                                  headers={"content-type": "text/event-stream"})
        return httpx.Response(200, json=OK)

    def client(self, timeout: Any = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self._handle), timeout=5.0)


@pytest.fixture
def console(monkeypatch):
    fake = _Console()
    monkeypatch.setenv("ROUTER_SERVING_ENABLED", "1")
    monkeypatch.setenv("DECIDE_ENABLED", "true")
    monkeypatch.setenv("CUSTOMER_CONSOLE_URL", CONSOLE_URL)
    monkeypatch.setenv("CUSTOMER_CONSOLE_ORG_KEY", ORG_KEY)
    get_settings.cache_clear()
    monkeypatch.setattr(console_resolve, "_new_http_client", fake.client)
    try:
        yield fake
    finally:
        get_settings.cache_clear()


def test_decide_with_run_attribution_inside_the_scope_does_not_raise(console) -> None:
    """Two callers splat ``run_attribution()`` into ``acb_llm.decide``. Inside
    the scope the dict holds ``build_id``, so ``decide`` must take it."""
    from acb_llm import BooleanQuestion, decide
    from acb_llm.routed import run_attribution

    async def go() -> Any:
        with build_scope(KEY):
            return await decide(
                "state", {"urgent": BooleanQuestion("Urgent?")}, **run_attribution())

    decision = asyncio.run(go())
    assert decision is not None
    assert console.requests[-1].headers[BUILD] == KEY


# ── 4. The header builder, the five clients and both hops ───────────────────


def test_the_builder_omits_none_and_keeps_every_other_value_as_given() -> None:
    base = dict(member="a@b.com", agent="w", module_slug="studio", run_id="r")
    assert BUILD not in console_resolve._attribution_headers(**base)
    assert BUILD not in console_resolve._attribution_headers(**base, build_id=None)
    for raw in (KEY, "", "abc"):
        out = console_resolve._attribution_headers(**base, build_id=raw)
        assert out[BUILD] == raw
        assert {k: v for k, v in out.items() if k != BUILD} == \
            console_resolve._attribution_headers(**base)


def test_each_console_client_takes_the_key() -> None:
    for fn in (console_resolve.chat_completion_on_console,
               console_resolve.stream_completion_on_console,
               console_resolve.decide_on_console,
               console_resolve.embeddings_on_console,
               console_resolve.transcribe_on_console):
        assert "build_id" in inspect.signature(fn).parameters, fn.__name__


async def _drain(agen) -> bytes:
    return b"".join([chunk async for chunk in agen])


def test_the_clients_send_the_key(console) -> None:
    asyncio.run(console_resolve.chat_completion_on_console(PAYLOAD, build_id=KEY))
    asyncio.run(_drain(console_resolve.stream_completion_on_console(
        {**PAYLOAD, "stream": True}, build_id=KEY)))
    asyncio.run(console_resolve.embeddings_on_console(
        {"model": "tier-embed", "input": ["x"]}, timeout=5.0, build_id=KEY))
    asyncio.run(console_resolve.transcribe_on_console(
        b"RIFF", filename="a.wav", content_type="audio/wav", build_id=KEY))
    assert [r.headers.get(BUILD) for r in console.requests] == [KEY] * 4


class _Req:
    """What the hops read off a Starlette Request: the headers and the body."""

    def __init__(self, headers: dict[str, str] | None = None) -> None:
        self.headers = httpx.Headers(headers or {})

    async def json(self) -> dict[str, Any]:
        return PAYLOAD


def _both_hops(headers: dict[str, str]) -> None:
    async def go() -> None:
        await v1_compat._serve_via_router(_Req(headers), PAYLOAD)
        resp = await v1_compat._serve_via_router_stream(
            _Req(headers), {**PAYLOAD, "stream": True})
        [chunk async for chunk in resp.body_iterator]

    asyncio.run(go())


@pytest.mark.parametrize("raw", [KEY, "abc", ""])
def test_both_hops_forward_the_raw_value(console, raw: str) -> None:
    """The gateway never parses the key, and never turns a bad value into
    "no header". The Console answers 400 to a bad value."""
    _both_hops({"X-CC-Build": raw})
    assert [r.headers.get(BUILD) for r in console.requests] == [raw, raw]


def test_no_header_crosses_neither_hop(console) -> None:
    _both_hops({})
    assert [BUILD.lower() in r.headers for r in console.requests] == [False, False]


def test_both_hops_read_the_header_in_one_place() -> None:
    src = (_ROOT / "apps/services/gateway/gateway/routes/v1_compat.py").read_text(
        encoding="utf-8")
    assert src.count("build_id=_build_id(request)") == 2
    assert src.count('"x-cc-build"') == 1


# ── 5. The Console's auth seam, with no database ────────────────────────────


def test_the_caller_field_defaults_to_no_key() -> None:
    pytest.importorskip("fastapi")
    from customer_console.auth import Caller

    assert Caller(organization_id="org", key_prefix="cc_live_x").build_id is None


def test_both_arms_read_the_header() -> None:
    pytest.importorskip("fastapi")
    from customer_console import auth

    for arm in (auth.organization_from_key, auth.organization_from_key_or_deployment):
        assert "x_cc_build" in inspect.signature(arm).parameters, arm.__name__
    src = inspect.getsource(auth.organization_from_key_or_deployment)
    assert "x_cc_build=x_cc_build" in src
    # SBX-7a moved the member half of the deployment arm into
    # `_caller_for_member`, so the two parses live there now. The arm must
    # still pass the header on to it.
    assert src.count("x_cc_build=x_cc_build") == 2
    member_half = inspect.getsource(auth._caller_for_member)
    assert "x_cc_build" in inspect.signature(auth._caller_for_member).parameters
    assert member_half.count("build_id=_build_id_of(x_cc_build)") == 2


@pytest.mark.parametrize("raw", ["", "abc", "b-" + "A" * 32])
def test_the_arm_answers_400_and_never_drops_the_value(raw: str) -> None:
    pytest.importorskip("fastapi")
    from customer_console.auth import _build_id_of
    from fastapi import HTTPException

    assert _build_id_of(None) is None
    assert _build_id_of(KEY) == KEY
    with pytest.raises(HTTPException) as exc:
        _build_id_of(raw)
    assert exc.value.status_code == 400
    assert exc.value.detail["reason"] == "build_id_invalid"


# ── 4. The two undercounts of the J3b-2a review (STU-J3b-2b) ────────────────


def test_the_ask_tool_attribution_carries_the_build_key() -> None:
    from acb_skills import decide_tools

    assert "build_id" not in decide_tools._attribution()
    with build_scope("k" * 16):
        assert decide_tools._attribution()["build_id"] == "k" * 16
    assert "build_id" not in decide_tools._attribution()


def test_the_embeddings_route_forwards_the_raw_build_header(monkeypatch) -> None:
    from gateway import main as gw
    from gateway.kb_index import embed

    seen: dict[str, Any] = {}

    async def fake_relay(texts, **kw):
        seen.update(kw)
        return 200, {"data": []}

    monkeypatch.setattr(embed, "relay", fake_relay)
    user = SimpleNamespace(email="a@example.com")
    req = gw.EmbeddingRequest(input="hi")

    def call(headers: dict[str, str]) -> None:
        seen.clear()
        request = SimpleNamespace(headers=headers)
        asyncio.run(gw.embeddings(req, request, user))

    call({"x-cc-build": "RAW Value"})
    assert seen["build_id"] == "RAW Value"
    call({})
    assert "build_id" not in seen


def test_the_embed_relay_passes_build_id_to_the_console(monkeypatch) -> None:
    from gateway.kb_index import embed

    seen: dict[str, Any] = {}

    async def fake(payload, **kw):
        seen.update(kw)
        return 200, {}

    monkeypatch.setattr(console_resolve, "embeddings_on_console", fake)
    asyncio.run(embed.relay(["t"], member=None, member_proven=False, build_id="b1"))
    assert seen["build_id"] == "b1"
