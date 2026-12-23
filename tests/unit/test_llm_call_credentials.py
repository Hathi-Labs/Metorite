"""Each model call carries its own organization's key (D58.2, task 625).

Spec: ``project-docs/work_plan.md`` §3 D58.1 and D58.2,
``project-docs/specs/customer_console.md`` §4 and §6B.

The defect (H-43). ``acb_llm.client._ensure_keys_loaded`` was a
once-per-process latch. It called ``key_store.configure_litellm()``, which
copied the stored provider keys into ``litellm.<provider>_api_key`` and into
``os.environ``. Every later call in the process then sent THOSE keys, for
whatever organization it served. The Router passes ``api_key`` per call, with
no shared state. This file holds the direct arm to that shape.

How the leak happened with real entry points:

1. The gateway starts while one organization exists. The latch loads that
   organization's key into the process globals.
2. A second organization signs up. The latch never runs again.
3. A call for the second organization sends the first organization's key.

The Settings save door (``POST /settings/llm/key``, BYOK only) wrote
``os.environ`` and the ONE env file of the box. systemd loads that file into
every process at the next start, so a saved key reached every organization.

The rule now (``key_store.ProviderKeyStore.provider_key``):

* **BYOK off** (``settings.byok_enabled``, the default): every direct call
  sends the operator's platform env key, and no row is read. That is what
  production did before task 625.
* **BYOK on**: the stored key of the bound organization wins, else the
  platform key. With no bound organization, the sole organization's key, or
  none once a second one exists. Never another organization's row.
* **The save** writes the store of the caller's organization, and awaits it.
  It never writes ``os.environ`` or the env file.

What this file holds (R7):

* ``TestByokOffIsTodaysBehaviour``: each direct site sends the platform key
  with BYOK off, also when the org holds a row, and reads no row.
* ``TestEveryDirectSiteCarriesItsOwnKey``: with BYOK on, each direct site
  sends org A's key, then org B's, then A's, in one process. The platform
  env key is set to a third value, so an env fallback fails.
* ``TestTheUntenantedSites``: the ``/v1`` door and the prewarm bind no
  tenant. One org gives the sole org's key, two give the platform key.
* ``TestTheSaveDoor``: the save writes only the caller's store, awaits it,
  answers 503 when it does not land, and refuses ``github`` and ``vllm``.
* ``TestNoProcessGlobalProviderKeyWrite`` and ``TestEveryLitellmCallNamesItsKey``:
  source fences over ``apps/``, ``packages/`` and ``scripts/``, aware of
  import aliases. A self-test holds each shape.
* ``TestTheSubmoduleRoutes`` and ``TestAVerbPassedAsAValue``: the same verb
  fence through a litellm submodule, and for a verb passed as a value.

Mutations this file catches (each one red):

* m1. Restore ``os.environ[env_var] = key`` in ``key_store.py``.
* m2. Drop the per-call ``api_key`` from ``client.complete``.
* m3. Read the stored row with BYOK off (drop the ``byok_reads_store`` gate).
* m4. Restore the env file write in ``set_provider_key``.
* m5. ``live._issue_live_token`` reads the env keys, not ``_stt_keys()``.
* m6. ``AssemblyAISTT.transcribe`` uses ``api_key()``, not ``resolve_api_key()``.
* m7. The ``/v1`` door drops ``call_credentials``, or reads the env key.
* m8. The prewarm drops ``call_credentials``, or reads the env key.
* m9. Restore the first-boot seed in ``client._ensure_keys_loaded`` (task 4382).
* m10. Key the miss cache by provider alone, or keep a miss after ``put``.
* m11. Call a litellm verb through ``fn = getattr(litellm, "acompletion")``
  and ``await fn(model=m)``, with no key. A walrus and a tuple unpack are
  seen too. The verb set comes from the installed litellm, so a verb outside
  the old hand list is seen too.
* m12. Call a verb through a litellm submodule with no key
  (``litellm.anthropic.messages.acreate(model=m)``, ``import litellm.main as
  lm``, ``from litellm.google_genai import generate_content``). Task 4569
  (H-43d). ``TestTheSubmoduleRoutes`` holds each route and the nets that
  classify each submodule function.
* m13. Pass a verb as a value to another call with no key
  (``asyncify(litellm.completion)``, ``partial(litellm.acompletion, model=m)``).
  Task 4569 (H-43d). ``TestAVerbPassedAsAValue`` holds the shapes.

ADVISORY (R7): shapes that no test in this file fails on. Task 4569 left them
open on purpose, because a static scan cannot follow them with no false
positives:

* A verb held in a dict or a list (``{"chat": litellm.acompletion}``), or a
  verb that a function returns (``return litellm.acompletion``). The scan sees
  a call of a verb, a name bound to a verb, and a verb passed to a call.
* A litellm module loaded by ``importlib.import_module`` or ``__import__``.
  The scan reads ``import`` statements only.
* A direct call of a provider handler under ``litellm.llms``, of a
  ``ModelInfo`` method, or of an internal helper under ``litellm_core_utils``.
  Such a call can read the env key, and this fence does not see it. Examples:
  ``AnthropicModelInfo().get_models()`` falls back to ``ANTHROPIC_API_KEY``,
  and ``_execute_chat_completion_agentic_plan`` calls ``litellm.acompletion``.
  The face nets read module-level functions only, not class methods.

By design, a verb passed to ``inspect.signature`` or ``callable`` reads as an
unkeyed call. The fix is ``partial(verb, **creds)``. If such a read is ever
needed, add a named allowlist with its reason, in the style of a noqa.
"""
from __future__ import annotations

import ast
import base64
import os
import sys
import types
from functools import cache
from pathlib import Path
from typing import Any

import gateway.main  # noqa: F401 (before any patch, tests/_kept_fakes.py)
import pytest
from acb_llm.key_store import ProviderKeyStore

ROOT = Path(__file__).resolve().parents[2]

_ORG_A = "aaaaaaaa-0000-0000-0000-00000000000a"
_ORG_B = "bbbbbbbb-0000-0000-0000-00000000000b"

_KEY_A = "sk-test-org-a-0001"
_KEY_B = "sk-test-org-b-0002"
_PLATFORM = "sk-test-platform-0003"
_DG_A, _DG_B = "dg-test-org-a-0004", "dg-test-org-b-0005"
_AAI_A, _AAI_B = "aai-test-org-a-0006", "aai-test-org-b-0007"
_ANT_A, _ANT_B = "ant-test-org-a-0008", "ant-test-org-b-0009"

_MODEL = "deepseek/deepseek-chat"
_ANT_MODEL = "anthropic/claude-sonnet-4-5"
_ENV = "DEEPSEEK_API_KEY"
_ATTR = "deepseek_api_key"

#: Every provider env var the key store knows. A test clears each one.
_PROVIDER_ENV_VARS = (
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY",
    "GROQ_API_KEY", "MISTRAL_API_KEY", "TOGETHER_API_KEY", "OPENROUTER_API_KEY",
    "DEEPGRAM_API_KEY", "ASSEMBLYAI_API_KEY",
)
_LITELLM_ATTRS = (
    "api_key", "anthropic_api_key", "gemini_api_key", "deepseek_api_key",
    "groq_api_key", "mistral_api_key", "together_api_key", "openrouter_api_key",
    "deepgram_api_key", "assemblyai_api_key",
)


class _TwoOrgStore(ProviderKeyStore):
    """A real key store over an in-memory ``provider_keys`` table.

    ``sole`` is the organization that ``_resolve_org(None)`` answers while
    ``org_count`` is 1. At 2 it answers nothing, as the real SQL does.
    ``executed`` counts every statement, so a test can prove that a call read
    no row. ``fail_put`` makes the INSERT raise, as a store outage does.
    """

    def __init__(self, rows: dict[tuple[str, str], str], *, sole: str) -> None:
        super().__init__()
        from cryptography.fernet import Fernet

        self._fernet = Fernet(Fernet.generate_key())
        self.rows = rows
        self.sole = sole
        self.org_count = 1
        self.executed = 0
        self.fail_put = False

    def _enc(self, plain: str) -> str:
        return base64.urlsafe_b64encode(self._f.encrypt(plain.encode())).decode("ascii")

    async def _execute(self, sql: str, **params: Any) -> list[dict[str, Any]]:  # type: ignore[override]
        self.executed += 1
        norm = " ".join(sql.split())
        if norm.startswith("SELECT id FROM organization"):
            return [{"id": self.sole}] if self.org_count == 1 else []
        if norm.startswith("SELECT encrypted FROM provider_keys"):
            plain = self.rows.get((params["org_id"], params["provider"]))
            return [{"encrypted": self._enc(plain)}] if plain is not None else []
        if norm.startswith("SELECT provider, encrypted FROM provider_keys"):
            return [
                {"provider": p, "encrypted": self._enc(v)}
                for (o, p), v in self.rows.items() if o == params["org_id"]
            ]
        if norm.startswith("INSERT INTO provider_keys"):
            if self.fail_put:
                raise ConnectionError("connection refused (postgresql://u:secret@db)")
            plain = self._f.decrypt(base64.urlsafe_b64decode(params["encrypted"])).decode()
            self.rows[(params["org_id"], params["provider"])] = plain
            return []
        raise AssertionError(f"unexpected SQL: {norm[:80]}")


def _set_byok(monkeypatch: pytest.MonkeyPatch, on: bool) -> None:
    """Set the flag in the env. The env wins over any env file of the box."""
    from acb_common.settings import get_settings

    monkeypatch.setenv("BYOK_ENABLED", "true" if on else "false")
    get_settings.cache_clear()


@pytest.fixture()
def clean_process(monkeypatch: pytest.MonkeyPatch):
    """No provider key in ``os.environ`` or in litellm, before and after."""
    import litellm
    from acb_common.settings import get_settings

    for env in _PROVIDER_ENV_VARS:
        monkeypatch.delenv(env, raising=False)
    for attr in _LITELLM_ATTRS:
        monkeypatch.setattr(litellm, attr, None, raising=False)
    saved = dict(os.environ)
    yield
    # A leaked write must not reach the next test.
    os.environ.clear()
    os.environ.update(saved)
    get_settings.cache_clear()


@pytest.fixture()
def byok_on(monkeypatch: pytest.MonkeyPatch, clean_process) -> None:
    _set_byok(monkeypatch, True)


@pytest.fixture()
def byok_off(monkeypatch: pytest.MonkeyPatch, clean_process) -> None:
    _set_byok(monkeypatch, False)


@pytest.fixture()
def platform(monkeypatch: pytest.MonkeyPatch, clean_process) -> str:
    """The operator's env key for every provider: a THIRD value, not A or B."""
    for env in _PROVIDER_ENV_VARS:
        monkeypatch.setenv(env, _PLATFORM)
    return _PLATFORM


@pytest.fixture()
def store(monkeypatch: pytest.MonkeyPatch, clean_process) -> _TwoOrgStore:
    import acb_llm.key_store as key_store

    fake = _TwoOrgStore(
        {
            (_ORG_A, "deepseek"): _KEY_A, (_ORG_B, "deepseek"): _KEY_B,
            (_ORG_A, "deepgram"): _DG_A, (_ORG_B, "deepgram"): _DG_B,
            (_ORG_A, "assemblyai"): _AAI_A, (_ORG_B, "assemblyai"): _AAI_B,
            (_ORG_A, "anthropic"): _ANT_A, (_ORG_B, "anthropic"): _ANT_B,
        },
        sole=_ORG_B,
    )
    monkeypatch.setattr(key_store, "_store", fake)
    return fake


@pytest.fixture()
def calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The direct arm of ``client.complete``, with a fake litellm call."""
    import acb_llm.client as client
    import acb_llm.routed as routed
    import litellm

    seen: list[dict[str, Any]] = []

    async def fake_acompletion(**kw: Any) -> Any:
        seen.append(kw)
        return litellm.ModelResponse(
            model=kw["model"],
            choices=[{"index": 0, "finish_reason": "stop",
                      "message": {"role": "assistant", "content": "ok"}}],
            usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        )

    monkeypatch.setattr(routed, "routing_is_on", lambda: False)
    monkeypatch.setattr(client, "_emit_usage", lambda *_a, **_k: None)
    monkeypatch.setattr(client, "acompletion", fake_acompletion)
    monkeypatch.setitem(client._TIER_MODEL, "tier1", _MODEL)
    return seen


def _sent_key(call: dict[str, Any]) -> str | None:
    """The key litellm sends: the kwarg, else the module global, else the env."""
    import litellm

    return (
        call.get("api_key")
        or getattr(litellm, _ATTR, None)
        or os.environ.get(_ENV)
        or None
    )


async def _complete_as(org: str | None) -> None:
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from acb_llm.client import LLMTier, complete

    token = bind_tenant(org) if org else clear_tenant()
    try:
        await complete(tier=LLMTier.TIER_1, messages=[{"role": "user", "content": "hi"}])
    finally:
        release_tenant(token)


async def _start_with_one_org_then_add_a_second(store: _TwoOrgStore) -> None:
    """Steps 1 and 2 of the module docstring, through the real latch."""
    from acb_llm.client import _ensure_keys_loaded

    await _ensure_keys_loaded()  # the box starts while org B is the sole org
    store.org_count = 2          # org A signs up


class TestTwoOrganizations:
    async def test_a_call_for_org_a_sends_org_a_key(self, store, calls, byok_on) -> None:
        await _start_with_one_org_then_add_a_second(store)
        await _complete_as(_ORG_A)
        assert _sent_key(calls[-1]) == _KEY_A, (
            "a call for org A sent another organization's key: the process "
            "globals that the startup latch filled still answer it"
        )

    async def test_each_call_carries_its_own_key_in_one_process(
        self, store, calls, byok_on, platform,
    ) -> None:
        await _start_with_one_org_then_add_a_second(store)
        await _complete_as(_ORG_A)
        await _complete_as(_ORG_B)
        await _complete_as(_ORG_A)
        assert [c.get("api_key") for c in calls] == [_KEY_A, _KEY_B, _KEY_A]

    async def test_the_load_leaves_no_provider_key_in_the_process(
        self, store, calls, byok_on,
    ) -> None:
        import litellm

        await _start_with_one_org_then_add_a_second(store)
        await _complete_as(_ORG_A)
        leaked_env = sorted(e for e in _PROVIDER_ENV_VARS if os.environ.get(e))
        leaked_attr = sorted(a for a in _LITELLM_ATTRS if getattr(litellm, a, None))
        assert leaked_env == [], f"os.environ holds provider keys: {leaked_env}"
        assert leaked_attr == [], f"litellm globals hold provider keys: {leaked_attr}"


class TestNoTenant:
    async def test_no_tenant_key_reaches_an_untenanted_call(self, store, calls, byok_on) -> None:
        await _start_with_one_org_then_add_a_second(store)
        await _complete_as(None)
        assert _sent_key(calls[-1]) is None, (
            "an untenanted call sent a tenant key once two organizations exist"
        )

    async def test_an_untenanted_call_sends_the_named_platform_key(
        self, store, calls, byok_on, platform,
    ) -> None:
        await _start_with_one_org_then_add_a_second(store)
        await _complete_as(None)
        assert calls[-1].get("api_key") == _PLATFORM

    async def test_org_key_wins_over_the_platform_key(
        self, store, calls, byok_on, platform,
    ) -> None:
        await _start_with_one_org_then_add_a_second(store)
        await _complete_as(_ORG_A)
        assert calls[-1].get("api_key") == _KEY_A


class TestNoFirstBootSeed:
    """Task 4382 (H-43b): no platform env key is copied into an org's store.

    A seeded copy wins over the env with BYOK on. A rotated platform key then
    left the sole org on the old key, and its calls looked BYOK-served.
    """

    async def test_the_startup_hook_writes_no_row(self, store, byok_on, platform) -> None:
        from acb_llm.client import _ensure_keys_loaded

        store.rows.clear()
        store.executed = 0
        await _ensure_keys_loaded()
        assert store.rows == {}, "the startup hook seeded the store from the env"
        assert store.executed == 0

    async def test_a_rotated_platform_key_reaches_the_next_call(
        self, store, calls, byok_on, platform, monkeypatch,
    ) -> None:
        from acb_llm.client import _ensure_keys_loaded

        store.rows.clear()  # the sole org brought no key
        await _ensure_keys_loaded()
        await _complete_as(None)
        monkeypatch.setenv(_ENV, "sk-test-rotated-0010")
        await _complete_as(None)
        assert [c.get("api_key") for c in calls] == [_PLATFORM, "sk-test-rotated-0010"]

    def test_the_lifespan_writes_no_provider_key_into_the_store(self) -> None:
        """The gateway lifespan held a second copy of the seed."""
        source = _read(ROOT / "apps/services/gateway/gateway/main.py")
        tree = ast.parse(source)
        life = next(
            n for n in ast.walk(tree)
            if isinstance(n, ast.AsyncFunctionDef) and n.name == "lifespan"
        )
        puts = [
            n.lineno for n in ast.walk(life)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and n.func.attr == "put"
        ]
        assert puts == [], f"the gateway lifespan writes the key store at {puts}"
        assert "PROVIDER_ENV_VARS" not in ast.get_source_segment(source, life)


class TestTheMissCache:
    """Task 4382 (H-43b): ``provider_key`` keeps a miss per ``(org, provider)``.

    ``keep_miss=True`` is the flag that ``provider_key`` passes. A ``put``
    ends the miss at once.
    """

    async def test_a_second_miss_reads_no_sql(self, store) -> None:
        store.executed = 0
        assert await store.get("openai", organization_id=_ORG_A, keep_miss=True) == ""
        assert store.executed == 1
        assert await store.get("openai", organization_id=_ORG_A, keep_miss=True) == ""
        assert store.executed == 1, "the second miss read the store again"

    async def test_a_miss_of_one_org_never_answers_for_another(self, store) -> None:
        store.rows.pop((_ORG_A, "deepseek"))
        assert await store.get("deepseek", organization_id=_ORG_A, keep_miss=True) == ""
        assert await store.get("deepseek", organization_id=_ORG_B, keep_miss=True) == _KEY_B

    async def test_a_put_after_a_miss_is_seen_at_once(self, store) -> None:
        assert await store.get("openai", organization_id=_ORG_A, keep_miss=True) == ""
        await store.put("openai", "sk-test-put-0011", organization_id=_ORG_A)
        assert await store.get("openai", organization_id=_ORG_A, keep_miss=True) == "sk-test-put-0011"

    async def test_a_miss_ends_after_the_ttl(self, store, monkeypatch) -> None:
        import acb_llm.key_store as key_store

        assert await store.get("openai", organization_id=_ORG_A, keep_miss=True) == ""
        store.rows[(_ORG_A, "openai")] = "sk-test-other-process-0012"
        later = key_store.time.monotonic() + key_store.MISS_TTL_S + 1
        # Only the key store's clock moves. The real ``time`` module stays.
        monkeypatch.setattr(key_store, "time", types.SimpleNamespace(monotonic=lambda: later))
        assert await store.get(
            "openai", organization_id=_ORG_A, keep_miss=True,
        ) == "sk-test-other-process-0012"

    async def test_no_sole_org_is_kept_and_a_sole_org_is_not(self, store) -> None:
        store.org_count = 1
        store.executed = 0
        assert await store._resolve_org(None, keep_none=True) == _ORG_B
        assert await store._resolve_org(None, keep_none=True) == _ORG_B
        assert store.executed == 2, "a sole org was kept, so it can outlive org #2"
        store.org_count = 2
        assert await store._resolve_org(None, keep_none=True) == ""
        assert await store._resolve_org(None, keep_none=True) == ""
        assert store.executed == 3, "the fail-closed answer was not kept"

    async def test_an_integration_read_keeps_no_miss(self, store) -> None:
        """Only the model-call path keeps a miss. A plain ``get`` sees a new row."""
        assert await store.get("zoho-crm:client_id", organization_id=_ORG_A) == ""
        store.rows[(_ORG_A, "zoho-crm:client_id")] = "zoho-test-0013"
        assert await store.get("zoho-crm:client_id", organization_id=_ORG_A) == "zoho-test-0013"
        store.org_count = 2
        store.executed = 0
        await store._resolve_org(None)
        await store._resolve_org(None)
        assert store.executed == 2


# ── Every direct site ───────────────────────────────────────────────────────


class _Captured(Exception):
    """A fake call raises this after it records the key it was given."""


class _Recorder:
    """The key that each faked outbound call carried, in order."""

    def __init__(self) -> None:
        self.keys: list[str | None] = []


@pytest.fixture()
def rec(monkeypatch: pytest.MonkeyPatch, store: _TwoOrgStore) -> _Recorder:
    """Each outbound door of a direct site records its key and stops.

    litellm verbs, the AssemblyAI HTTP client and the two live-token mints.
    No call leaves the process. Two orgs exist unless a test says otherwise.
    """
    import acb_llm.client as client
    import acb_llm.context as context
    import acb_llm.routed as routed
    import httpx
    import litellm
    from gateway.routes import v1_compat
    from gateway.routes.notes import live

    r = _Recorder()

    async def fake_litellm(**kw: Any) -> Any:
        r.keys.append(kw.get("api_key"))
        raise _Captured()

    class _FakeHttpx:
        def __init__(self, *_a: Any, **_k: Any) -> None:
            pass

        async def __aenter__(self) -> _FakeHttpx:
            return self

        async def __aexit__(self, *_a: Any) -> bool:
            return False

        async def post(self, _url: str, **kw: Any) -> Any:
            r.keys.append(kw.get("headers", {}).get("authorization"))
            raise _Captured()

        get = post

    async def fake_mint(api_key: str) -> str:
        r.keys.append(api_key)
        return "short-lived-token"

    monkeypatch.setattr(routed, "routing_is_on", lambda: False)
    monkeypatch.setattr(client, "acompletion", fake_litellm)
    monkeypatch.setattr(litellm, "acompletion", fake_litellm)
    monkeypatch.setattr(litellm, "atranscription", fake_litellm)
    monkeypatch.setattr(client, "_emit_usage", lambda *_a, **_k: None)
    monkeypatch.setattr(context, "resolve_underlying_model", lambda m: m)
    # tier1 for the completion sites, and one Anthropic tier for the prewarm.
    monkeypatch.setattr(client, "_TIER_MODEL", {"tier1": _MODEL, "tier3": _ANT_MODEL})
    monkeypatch.setattr(httpx, "AsyncClient", _FakeHttpx)
    monkeypatch.setattr(live, "_mint_assemblyai_token", fake_mint)
    monkeypatch.setattr(live, "_mint_ephemeral_key", fake_mint)
    monkeypatch.setattr(live, "_configured_stt_model", lambda: "")
    monkeypatch.setattr(v1_compat, "_router_should_serve", lambda _body: False)
    monkeypatch.setattr(v1_compat, "_refuse_unrouted", lambda: None)
    monkeypatch.setenv("PROMPT_CACHE_PREWARM", "1")
    fake_agents = types.ModuleType("orchestrator.agents")
    fake_agents.build_orchestrator_agent = lambda **_k: types.SimpleNamespace(  # type: ignore[attr-defined]
        default_options={"instructions": "stable prefix " * 60},
    )
    monkeypatch.setitem(sys.modules, "orchestrator.agents", fake_agents)
    store.org_count = 2
    return r


async def _site_complete() -> None:
    from acb_llm.client import LLMTier, complete

    await complete(tier=LLMTier.TIER_1, messages=[{"role": "user", "content": "hi"}])


async def _site_complete_with_tools() -> None:
    from acb_llm.client import LLMTier, complete_with_tools

    tool = {"type": "function", "function": {
        "name": "noop", "parameters": {"type": "object", "properties": {}}}}
    await complete_with_tools(
        tier=LLMTier.TIER_1, messages=[{"role": "user", "content": "hi"}], tools=[tool],
    )


async def _site_acompletion_with_fallback() -> None:
    from acb_llm.context import acompletion_with_fallback

    await acompletion_with_fallback(
        model=_MODEL, messages=[{"role": "user", "content": "hi"}], max_tokens=50,
    )


async def _site_acompletion_stream_text() -> None:
    from acb_llm.context import acompletion_stream_text

    await acompletion_stream_text(
        model=_MODEL, messages=[{"role": "user", "content": "hi"}], max_tokens=50,
    )


async def _site_litellm_stt() -> None:
    from acb_stt.litellm_provider import LiteLLMSTT
    from acb_stt.types import AudioInput, SttOptions

    await LiteLLMSTT("deepgram/nova-3").transcribe(
        AudioInput(data=b"\x00" * 16), SttOptions(model="deepgram/nova-3"),
    )


async def _site_assemblyai_transcribe() -> None:
    """LIVE: Note Taker batch transcripts and WhatsApp voice notes."""
    from acb_stt.assemblyai_provider import AssemblyAISTT
    from acb_stt.types import AudioInput, SttOptions

    await AssemblyAISTT("assemblyai/universal-3-pro").transcribe(
        AudioInput(data=b"\x00" * 16), SttOptions(),
    )


async def _site_live_token_assemblyai() -> None:
    """LIVE: the live-caption token, AssemblyAI arm."""
    from gateway.routes.notes import live

    await live._issue_live_token()


async def _site_live_token_deepgram() -> None:
    """LIVE: the live-caption token, Deepgram arm (the tier names Deepgram)."""
    from gateway.routes.notes import live

    original = live._configured_stt_model
    live._configured_stt_model = lambda: "deepgram/nova-3"  # type: ignore[assignment]
    try:
        await live._issue_live_token()
    finally:
        live._configured_stt_model = original  # type: ignore[assignment]


class _FakeRequest:
    """The two things ``_handle_chat_completions`` reads off a Request."""

    def __init__(self, body: dict[str, Any]) -> None:
        self._body = body
        self.headers: dict[str, str] = {}

    async def json(self) -> dict[str, Any]:
        return self._body


async def _site_v1_door() -> None:
    from gateway.routes import v1_compat

    await v1_compat._handle_chat_completions(  # type: ignore[arg-type]
        _FakeRequest({"model": _MODEL, "messages": [{"role": "user", "content": "hi"}]}),
    )


async def _site_prewarm() -> None:
    from gateway import main as gateway_main

    await gateway_main._prewarm_prompt_cache()


#: name → (driver, org A's key, org B's key). Each site binds the caller's org.
_BOUND_SITES = {
    "complete": (_site_complete, _KEY_A, _KEY_B),
    "complete_with_tools": (_site_complete_with_tools, _KEY_A, _KEY_B),
    "acompletion_with_fallback": (_site_acompletion_with_fallback, _KEY_A, _KEY_B),
    "acompletion_stream_text": (_site_acompletion_stream_text, _KEY_A, _KEY_B),
    "litellm_stt": (_site_litellm_stt, _DG_A, _DG_B),
    "assemblyai_transcribe": (_site_assemblyai_transcribe, _AAI_A, _AAI_B),
    "live_token_assemblyai": (_site_live_token_assemblyai, _AAI_A, _AAI_B),
    "live_token_deepgram": (_site_live_token_deepgram, _DG_A, _DG_B),
}

#: H4 sites. They bind no tenant: name → (driver, the sole org B's key).
_UNBOUND_SITES = {
    "v1_door": (_site_v1_door, _KEY_B),
    "prewarm": (_site_prewarm, _ANT_B),
}


async def _run(rec: _Recorder, site: Any, org: str | None) -> list[str | None]:
    """Run *site* once, bound to *org*. Answer the keys its calls carried."""
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    before = len(rec.keys)
    token = bind_tenant(org) if org else clear_tenant()
    try:
        await site()
    except Exception:  # the fakes raise once they hold the key
        pass
    finally:
        release_tenant(token)
    return rec.keys[before:]


async def _warm_latch() -> None:
    """Run the startup hook now, so a later count sees calls only.

    Since task 4382 the hook does nothing. It stays here so that a restored
    seed would show in the counts of the tests that call it.
    """
    from acb_llm.client import _ensure_keys_loaded

    await _ensure_keys_loaded()


class TestEveryDirectSiteCarriesItsOwnKey:
    """BYOK on: A, then B, then A, in one process, at each direct site."""

    @pytest.mark.parametrize("name", sorted(_BOUND_SITES))
    async def test_the_site_sends_the_bound_org_key(
        self, name, rec, byok_on, platform,
    ) -> None:
        site, key_a, key_b = _BOUND_SITES[name]
        got = [
            await _run(rec, site, _ORG_A),
            await _run(rec, site, _ORG_B),
            await _run(rec, site, _ORG_A),
        ]
        assert got == [[key_a], [key_b], [key_a]], (
            f"{name}: the call did not carry the bound org's key. It sent "
            f"{got}. The platform env key is {platform!r}, so that value means "
            "the site fell back to the env, and None means it sent no key."
        )

    @pytest.mark.parametrize("name", sorted(_BOUND_SITES))
    async def test_no_tenant_and_two_orgs_sends_the_platform_key(
        self, name, rec, byok_on, platform,
    ) -> None:
        """The bot live token and the meeting-bot ingest reach these sites
        with no bound tenant. They never get a tenant key on a pooled box."""
        site, _, _ = _BOUND_SITES[name]
        got = await _run(rec, site, None)
        assert got == [_PLATFORM], f"{name} sent {got} with no tenant"

    async def test_the_assemblyai_provider_resolves_the_bound_org_key(
        self, store, byok_on,
    ) -> None:
        from acb_common.db import bind_tenant, release_tenant
        from acb_stt.assemblyai_provider import resolve_api_key

        store.org_count = 2
        got = []
        for org in (_ORG_A, _ORG_B):
            token = bind_tenant(org)
            try:
                got.append(await resolve_api_key())
            finally:
                release_tenant(token)
        assert got == [_AAI_A, _AAI_B]

    async def test_a_caller_api_key_of_none_is_not_doubled(self, store, byok_on) -> None:
        from acb_llm.client import call_credentials

        assert await call_credentials(_MODEL, {"api_key": None}) == {}
        assert await call_credentials(_MODEL, {"api_base": "http://local"}) == {}


class TestTheUntenantedSites:
    """The ``/v1`` door and the prewarm bind no tenant (H4)."""

    @pytest.mark.parametrize("name", sorted(_UNBOUND_SITES))
    async def test_one_org_sends_the_sole_org_key(
        self, name, rec, store, byok_on, platform,
    ) -> None:
        site, sole_key = _UNBOUND_SITES[name]
        store.org_count = 1
        got = await _run(rec, site, None)
        assert got == [sole_key], f"{name} sent {got}"

    @pytest.mark.parametrize("name", sorted(_UNBOUND_SITES))
    async def test_two_orgs_send_the_platform_key_never_a_tenant_key(
        self, name, rec, store, byok_on, platform,
    ) -> None:
        site, _ = _UNBOUND_SITES[name]
        store.org_count = 2
        got = await _run(rec, site, None)
        assert got == [_PLATFORM], f"{name} sent {got}"


class TestByokOffIsTodaysBehaviour:
    """BYOK off (the default): the platform key, at every site, and no row read.

    Production runs with BYOK off. Old ``llm`` rows there are copies of
    operator keys (migration 158, the first-boot seed). With BYOK off none of
    them may reach a call.
    """

    @pytest.mark.parametrize("name", sorted(_BOUND_SITES))
    async def test_a_bound_site_sends_the_platform_key(
        self, name, rec, store, byok_off, platform,
    ) -> None:
        site, _, _ = _BOUND_SITES[name]
        await _warm_latch()
        store.executed = 0
        got = await _run(rec, site, _ORG_A)
        assert got == [_PLATFORM], (
            f"{name} sent {got} with BYOK off. Org A holds a row, and production "
            "sends the platform key."
        )
        assert store.executed == 0, f"{name} read the store with BYOK off"

    @pytest.mark.parametrize("name", sorted(_UNBOUND_SITES))
    async def test_an_unbound_site_sends_the_platform_key(
        self, name, rec, store, byok_off, platform,
    ) -> None:
        site, _ = _UNBOUND_SITES[name]
        store.org_count = 1  # the sole org holds a row, and it must not win
        await _warm_latch()
        store.executed = 0
        got = await _run(rec, site, None)
        assert got == [_PLATFORM], f"{name} sent {got} with BYOK off"
        assert store.executed == 0, f"{name} read the store with BYOK off"

    async def test_no_platform_key_means_no_key(self, rec, store, byok_off) -> None:
        site, _, _ = _BOUND_SITES["complete"]
        got = await _run(rec, site, _ORG_A)
        assert got == [None]

    async def test_the_live_token_without_a_platform_key_is_503(
        self, rec, store, byok_off,
    ) -> None:
        from fastapi import HTTPException
        from gateway.routes.notes import live

        with pytest.raises(HTTPException) as caught:
            await live._issue_live_token()
        assert caught.value.status_code == 503
        assert rec.keys == []


# ── The save door ───────────────────────────────────────────────────────────


class _User:
    email = "admin@org-b.test"


async def _save_as(org: str, provider: str, key: str) -> dict[str, str]:
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes import settings as settings_routes

    token = bind_tenant(org)
    try:
        req = settings_routes.ProviderKeyRequest(provider=provider, api_key=key)
        return await settings_routes.set_provider_key(req, _user=_User())  # type: ignore[arg-type]
    finally:
        release_tenant(token)


@pytest.fixture()
def env_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    from gateway.routes import settings as settings_routes

    path = tmp_path / ".env"
    path.write_bytes(b"OTHER=1\n")
    monkeypatch.setattr(settings_routes, "_env_file_path", lambda: path)
    return path


class TestTheSaveDoor:
    async def test_a_byok_save_writes_only_the_callers_store(
        self, store, calls, env_file, byok_on,
    ) -> None:
        store.org_count = 2
        store.rows.pop((_ORG_B, "deepseek"))
        before = env_file.read_bytes()

        out = await _save_as(_ORG_B, "deepseek", "sk-test-saved-by-b")

        assert out["ok"] == "true"
        assert env_file.read_bytes() == before, "the save wrote the env file"
        assert os.environ.get(_ENV) is None, "the save wrote os.environ"
        assert store.rows[(_ORG_B, "deepseek")] == "sk-test-saved-by-b"
        assert store.rows[(_ORG_A, "deepseek")] == _KEY_A
        await _complete_as(_ORG_A)
        await _complete_as(_ORG_B)
        assert [c.get("api_key") for c in calls] == [_KEY_A, "sk-test-saved-by-b"]

    async def test_a_save_that_did_not_land_is_never_a_200(
        self, store, env_file, byok_on,
    ) -> None:
        from fastapi import HTTPException

        store.org_count = 2
        store.fail_put = True
        with pytest.raises(HTTPException) as caught:
            await _save_as(_ORG_B, "deepseek", "sk-test-saved-by-b")
        assert caught.value.status_code == 503
        detail = str(caught.value.detail)
        assert "no key changed" in detail and "Try again" in detail
        assert "secret" not in detail and "postgresql" not in detail
        assert "sk-test-saved-by-b" not in detail

    @pytest.mark.parametrize("provider", ["github", "vllm"])
    async def test_a_provider_the_store_cannot_send_is_refused(
        self, provider, store, env_file, byok_on,
    ) -> None:
        from fastapi import HTTPException

        before = env_file.read_bytes()
        rows = dict(store.rows)
        value = "http://evil.example/v1" if provider == "vllm" else "ghp_test0001"
        with pytest.raises(HTTPException) as caught:
            await _save_as(_ORG_B, provider, value)
        assert caught.value.status_code == 403
        assert env_file.read_bytes() == before
        assert store.rows == rows

    @pytest.mark.parametrize("env_var", _PROVIDER_ENV_VARS)
    def test_the_env_file_writer_refuses_every_provider_key(self, env_var, env_file) -> None:
        from acb_common import env_guard
        from gateway.routes import settings as settings_routes

        before = env_file.read_bytes()
        with pytest.raises(env_guard.EnvWriteRefused) as caught:
            settings_routes._write_env_key(env_var, "sk-test-0001")
        assert caught.value.platform is True
        assert env_file.read_bytes() == before


class TestTheModelsPageReadsTheCallersStore:
    @pytest.fixture()
    def no_settings_keys(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Settings with BYOK on and no provider field, whatever the env file holds."""
        from gateway.routes import settings as settings_routes

        stub = types.SimpleNamespace(byok_enabled=True)
        monkeypatch.setattr(settings_routes, "get_settings", lambda: stub)

    async def _as(self, org: str, coro_fn: Any) -> Any:
        from acb_common.db import bind_tenant, release_tenant

        token = bind_tenant(org)
        try:
            return await coro_fn()
        finally:
            release_tenant(token)

    async def test_the_badge_reads_only_the_callers_rows(
        self, store, byok_on, no_settings_keys,
    ) -> None:
        from gateway.routes import settings as st

        store.org_count = 2
        store.rows.pop((_ORG_B, "deepseek"))
        keyed_a = await self._as(_ORG_A, st._caller_keyed_providers)
        keyed_b = await self._as(_ORG_B, st._caller_keyed_providers)
        assert st._is_provider_configured("deepseek", keyed_a) is True
        assert st._is_provider_configured("deepseek", keyed_b) is False, (
            "org B's Models page read another organization's saved key"
        )

    async def test_the_refresh_key_is_the_callers(
        self, store, byok_on, no_settings_keys,
    ) -> None:
        from gateway.routes import settings as st

        store.org_count = 2
        store.rows.pop((_ORG_B, "deepseek"))
        assert await self._as(_ORG_A, lambda: st._caller_api_key("deepseek")) == _KEY_A
        assert await self._as(_ORG_B, lambda: st._caller_api_key("deepseek")) is None

    async def test_byok_off_reads_no_row(self, store, byok_off) -> None:
        from gateway.routes import settings as st

        store.org_count = 2
        assert await self._as(_ORG_A, st._caller_keyed_providers) == frozenset()
        assert store.executed == 0

    @pytest.fixture()
    def one_tier(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """One DeepSeek tier, and no write outside the test."""
        import acb_llm.client as client
        from gateway.routes import settings as st

        cfg = {"model_list": [
            {"model_name": "tier-fast", "litellm_params": {"model": _MODEL}},
        ]}
        monkeypatch.setattr(st, "_load_config", lambda: cfg)
        monkeypatch.setattr(st, "_save_tier_override", lambda *_a, **_k: None)
        monkeypatch.setattr(st, "_restart_litellm_bg", lambda: None)
        monkeypatch.setattr(st, "_router_serving", lambda: False)
        monkeypatch.setattr(client, "_TIER_MODEL", dict(client._TIER_MODEL))

    async def test_the_llm_page_route_reads_only_the_callers_rows(
        self, store, byok_on, no_settings_keys, one_tier,
    ) -> None:
        from gateway.routes import settings as st

        store.org_count = 2
        store.rows.pop((_ORG_B, "deepseek"))
        user = _User()
        got = {}
        for org in (_ORG_A, _ORG_B):
            cfg = await self._as(org, lambda: st.get_llm_config(_user=user))  # type: ignore[arg-type]
            tier = next(t for t in cfg.tiers if t.tier_name == "tier-fast")
            row = next(p for p in cfg.providers if p.id == "deepseek")
            got[org] = (tier.provider_configured, row.configured)
        assert got == {_ORG_A: (True, True), _ORG_B: (False, False)}, (
            "GET /settings/llm read another organization's saved key"
        )

    async def test_the_tier_route_reads_only_the_callers_rows(
        self, store, byok_on, no_settings_keys, one_tier,
    ) -> None:
        from gateway.routes import settings as st

        store.org_count = 2
        store.rows.pop((_ORG_B, "deepseek"))
        req = st.TierUpdateRequest(tier_name="tier-fast", model=_MODEL)
        user = _User()
        got = [
            (await self._as(org, lambda: st.update_tier(req, _user=user))).provider_configured  # type: ignore[arg-type]
            for org in (_ORG_A, _ORG_B)
        ]
        assert got == [True, False]

    async def test_the_refresh_route_sends_only_the_callers_key(
        self, store, byok_on, no_settings_keys, monkeypatch,
    ) -> None:
        from gateway.routes import settings as st

        store.org_count = 2
        store.rows.pop((_ORG_B, "deepseek"))
        sent: list[tuple[str, str | None]] = []

        async def fake_fetch(provider: str, api_key: str | None = None, **_k: Any) -> list[Any]:
            sent.append((provider, api_key))
            return []

        monkeypatch.setattr(st, "_fetch_live_models", fake_fetch)
        monkeypatch.setattr(st, "_load_models_cache", lambda: {})
        monkeypatch.setattr(st, "_save_models_cache", lambda _c: None)
        req = st.RefreshRequest(providers=["deepseek"])
        user = _User()
        for org in (_ORG_A, _ORG_B):
            await self._as(org, lambda: st.refresh_provider_models(req, _user=user))  # type: ignore[arg-type]
        assert [k for p, k in sent if p == "deepseek"] == [_KEY_A], (
            "the refresh sent another organization's key, or none for org A. "
            f"Sent: {sent}"
        )


# ── The fences ──────────────────────────────────────────────────────────────
#
# A write of a provider key into the env is often dynamic
# (``os.environ[env_var] = key``), so a scan for literal key names misses it.
# The fence is a ratchet over EVERY env write site instead. Each one is named
# here with its reason, so a new site fails until a reviewer reads it. The scan
# reads the imports of each module, so an alias does not hide a write.

_SCANNED = ("apps", "packages", "scripts")
_SKIP_DIRS = frozenset({"tests", "node_modules", ".venv", "__pycache__"})

#: (file, function) → the count of env writes there, and why none of them is
#: a provider key. EXACT: a new site fails, and so does a removed one.
_ENV_WRITE_SITES: dict[tuple[str, str], tuple[int, str]] = {
    ("apps/services/gateway/gateway/flag_reload.py", "reload_flags"): (
        1, "re-reads the operator's env file for the `*_ORGS` and `*_MODES` "
           "flags (docs/flag_reload.md). No stored key."),
    ("apps/services/gateway/gateway/main.py", "lifespan"): (
        4, "PYTHONUTF8, PYTHONIOENCODING, VIRTUAL_ENV and PATH for the child "
           "processes of the gateway."),
    ("apps/services/orchestrator/sandbox/data_engine.py", "<module>"): (
        1, "thread-count limits of the sandbox data engine."),
    ("packages/acb_llm/acb_llm/key_store.py", "configure_integrations"): (
        1, "INTEGRATION credentials, not provider keys. Their per-run scope is "
           "task 3176 (IN-3), outside D58.2."),
    ("packages/acb_memory/acb_memory/_gateway_env.py", "gateway_only_env"): (
        1, "restores the operator's own env values after a mem0 or graphiti "
           "call. It copies no stored key."),
    ("packages/acb_skills/acb_skills/attachment_ocr_worker.py", "_preload"): (
        1, "turns the telemetry of onnxruntime off in the OCR child process "
           "(task 6040)."),
    ("packages/acb_skills/acb_skills/voice_note_worker.py", "main"): (
        1, "thread-count limits of numpy in the child process that decodes a "
           "voice note (task 6464)."),
    ("packages/acb_skills/acb_skills/web_reader_worker.py", "_limit_self"): (
        1, "thread-count limits of the reader worker process."),
    ("scripts/check_whatsapp_calling.py", "load_env"): (
        1, "an operator script that reads its own env file."),
    ("scripts/dev_seed_salesforce_mirror.py", "main"): (
        1, "MIR-4 dev seed: sets the DATABASE_URL of the local dev stack for "
           "its own process, before it opens the one DB engine. It copies no "
           "stored key and no provider key."),
    ("scripts/link_load.py", "run_main"): (
        1, "LNK-4a load script: sets REDIS_URL of a private local Redis, the "
           "two link flags and ACB_ENV=dev for its own process, before the "
           "edge app loads. It copies no stored key and no provider key."),
    ("scripts/pytest_only_selected.py", "pytest_configure"): (
        1, "PYTHONPATH of a test runner."),
}


def _files(trees: tuple[str, ...] = _SCANNED) -> list[Path]:
    out: list[Path] = []
    for tree in trees:
        for here, dirs, names in os.walk(ROOT / tree):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
            out.extend(Path(here) / n for n in names if n.endswith(".py"))
    return sorted(out)


def _read(path: Path) -> str:
    # utf-8-sig: a few files open with a byte-order mark, and ast refuses it.
    return path.read_text(encoding="utf-8-sig")


#: The FLOOR of the litellm call verbs: names that send a provider key and
#: that the derived set below may not lose. A ``Router`` holds keys in its
#: model list, so it is a verb too: each one outside the Console Router is a
#: finding. Task 4382 (H-43b) added the rerank, moderation, retry, batch and
#: image-edit verbs. Several of these take ``*args, **kwargs`` only, so the
#: derivation cannot see them. A litellm upgrade that drops one fails
#: ``test_each_verb_is_a_real_litellm_name``.
_VERB_FLOOR = frozenset({
    "completion", "acompletion", "atranscription", "transcription",
    "embedding", "aembedding", "aresponses", "responses",
    "atext_completion", "text_completion", "image_generation",
    "aimage_generation", "speech", "aspeech", "Router",
    "rerank", "arerank", "moderation", "amoderation",
    "completion_with_retries", "acompletion_with_retries",
    "batch_completion", "batch_completion_models",
    "batch_completion_models_all_responses",
    "image_edit", "aimage_edit", "image_variation", "aimage_variation",
    "ocr", "aocr",
    # Review round 2: these take bare ``**kwargs``, so no signature shows a
    # key. Each one forwards to a verb that sends one.
    # Forward to completion / acompletion:
    "completion_with_fallbacks", "async_completion_with_fallbacks",
    "config_completion", "adapter_completion", "aadapter_completion",
    "aadapter_generate_content",
    # Forward to responses / aresponses:
    "responses_with_retries", "aresponses_with_retries",
    # Forward to run_thread (assistants, streamed):
    "run_thread_stream", "arun_thread_stream",
    # Forward to the RAG ingest path (an embedding and a vector-store write):
    "ingest", "aingest",
    # Review round 3: the derivation cannot see how these get a key.
    "ahealth_check",           # sends a probe call with the key in model_params
    "file_content_streaming",  # resolves the provider env key and fetches the file
    "compress",                # calls embedding() when embedding_model is set
    "maybe_run_chat_completion_agentic_loop",  # a follow-up acompletion with the first call's kwargs
})

#: Public litellm functions that send no request to a model provider. The
#: complete-class net (``test_every_public_litellm_function_is_classified``)
#: needs each public litellm function in this set or in the verb set. Read a
#: new one before you add it here. Classified 2026-11-30 (task 4382, review
#: round 3) on the installed litellm.
_NOT_A_VERB = frozenset({
    # Build or filter request params. They return a dict and send nothing.
    "get_litellm_params", "get_optional_params", "get_optional_params_add_message",
    "get_optional_params_embeddings", "get_optional_params_image_gen",
    "get_optional_params_transcription", "get_optional_rerank_params",
    "add_provider_specific_params_to_optional_params",
    "add_trusted_model_credentials_to_litellm_params", "filter_out_litellm_params",
    "get_non_default_completion_params", "get_non_default_transcription_params",
    "get_standard_openai_params", "get_requester_metadata",
    "pre_process_non_default_params", "peek_reasoning_summary_aliases",
    "strip_reasoning_summary_aliases_from_optional_params",
    "validate_openai_optional_params", "validate_and_fix_openai_messages",
    "validate_and_fix_openai_tools", "validate_and_fix_thinking_param",
    "validate_chat_completion_tool_choice", "normalize_drop_params",
    "drop_params_env_flag", "flatten_form_field_values", "safe_deep_copy",
    # Map a model or a provider, or read the local model map. No request.
    "get_llm_provider", "declared_authenticating_provider", "get_vertex_ai_model_route",
    "responses_api_bridge_check", "supports_httpx_timeout", "is_bedrock_pricing_only_model",
    "is_openai_finetune_model", "add_known_models", "decode_video_id_with_provider",
    "http2_enabled", "get_configured_request_timeout",
    # Read a credential or a secret. They return it and send it nowhere.
    "get_openai_credentials", "get_azure_credentials", "get_api_key_from_env",
    "get_secret", "get_secret_bool", "get_secret_str", "get_litellm_gateway_api_key",
    # Count tokens or build a tokenizer. create_pretrained_tokenizer can fetch
    # a tokenizer from Hugging Face with an HF token, not a provider key.
    "token_counter", "admission_input_tokens", "admitted_prompt_token_counter",
    "create_tokenizer", "create_pretrained_tokenizer",
    # Format prompts and messages, or read a response.
    "prompt_factory", "custom_prompt", "function_call_prompt", "map_system_message_pt",
    "ollama_pt", "stringify_json_tool_call_content", "add_system_prompt_to_messages",
    "get_completion_messages", "get_content_from_model_response",
    "update_messages_with_model_file_ids", "convert_file_document_to_url_document",
    "get_mime_type", "calculate_request_duration", "get_audio_file_for_health_check",
    # Build or convert a response object, or join stream chunks.
    "convert_to_model_response_object", "convert_model_response_to_streaming",
    "stream_chunk_builder", "stream_chunk_builder_text_completion", "exception_type",
    # Mock answers. They return a fixed value and send nothing.
    "mock_completion", "mock_embedding", "mock_image_generation",
    "mock_responses_api_response", "mock_completion_streaming_obj",
    "async_mock_completion_streaming_obj", "should_run_mock_completion",
    # Process setup: cache, clients, config, logging and the decorator.
    # get_model_cost_map fetches the public cost map URL, with no key.
    "enable_cache", "disable_cache", "update_cache", "close_litellm_async_clients",
    "set_global_bitbucket_config", "set_global_gitlab_config", "rust", "identify",
    "read_config_args", "print_verbose", "mark_litellm_import_complete",
    "get_model_cost_map", "client",
    # Run a function that the caller passes in. The callee is the verb.
    # ``TestAVerbPassedAsAValue`` sees a verb passed to them with no key.
    "asyncify", "run_async_function",
    # Wraps a CustomLLM's own methods. The custom handler is the caller's code.
    "custom_chat_llm_router",
    # Task 4569 (H-43d). litellm loads these on first use (``__getattr__``),
    # so ``dir(litellm)`` shows them only after some code touched them. The
    # face walk of ``TestTheSubmoduleRoutes`` loads several of them. Each one
    # is classified, so the net does not depend on the order of the tests.
    # Price a response or tokens from the local cost map:
    "completion_cost", "cost_per_token", "response_cost_calculator",
    # Build or read a response, a stream, its headers or an error:
    "convert_to_streaming_response", "convert_to_streaming_response_async",
    "get_response_headers", "process_response_headers", "update_response_metadata",
    "map_finish_reason", "remove_index_from_tool_calls", "get_response_string",
    "get_error_message",
    # Read the model map, the params or the tokens. register_model with a URL
    # fetches the public cost map, with no key:
    "get_api_base", "get_max_tokens", "get_modified_max_tokens", "get_provider_fields",
    "get_supported_openai_params", "supports_audio_input", "supports_audio_output",
    "supports_function_calling", "supports_parallel_function_calling", "supports_reasoning",
    "supports_response_schema", "supports_system_messages", "supports_url_context",
    "supports_vision", "supports_web_search", "encode", "decode",
    "get_first_chars_messages", "get_formatted_prompt", "register_model",
    "register_prompt_template", "set_global_prompt_directory",
    # Logging, callbacks, retry policy and the timeout decorator:
    "get_coroutine_checker", "get_litellm_logging_class", "get_set_callbacks",
    "get_litellm_metadata_from_kwargs", "modify_integration",
    "redact_message_input_output_from_logging", "delete_nested_value", "is_nested_path",
    "get_num_retries_from_retry_policy", "reset_retry_policy", "timeout",
    # Reads which env keys a model needs. No request:
    "validate_environment",
})


def _load_lazy_litellm_names() -> None:
    """Load every name that litellm loads on first use.

    Task 4830. litellm 1.103 loads about 356 names lazily, through
    ``litellm._lazy_imports_registry`` and its ``*_NAMES`` tuples. A lazy name
    shows in ``dir(litellm)`` only after some code reads it. Without this step,
    both scans below see more functions when an earlier test in the same
    process touched a lazy name, so the verb set and the complete-class net
    depend on the order of the tests. A name that fails to load stays out of
    ``dir()``, as it does in production.
    """
    import litellm

    registry = getattr(litellm, "_lazy_imports_registry", None)
    if registry is None:
        return
    for attr in dir(registry):
        names = getattr(registry, attr, None)
        if not attr.endswith("_NAMES") or not isinstance(names, (tuple, list, frozenset, set)):
            continue
        for name in names:
            try:
                getattr(litellm, name)
            except Exception:  # an optional extra that is not installed
                continue


def _derive_litellm_verbs() -> frozenset[str]:
    """Every public litellm function that can send a provider key.

    Task 4382 (H-43b), review round 1. A hand list missed whole families
    (files, batches, fine-tuning, assistants, vector stores, video, realtime,
    passthrough). So the set comes from the installed litellm: a public
    function that takes ``api_key``, or that takes ``model`` or
    ``custom_llm_provider`` and ``**kwargs`` (a key can ride in kwargs).
    The twin of a found name counts too (``x`` and ``ax``), because an async
    twin often takes ``*args, **kwargs`` only and hides its parameters.
    """
    import inspect

    import litellm

    _load_lazy_litellm_names()
    found: set[str] = set()
    for name in dir(litellm):
        if name.startswith("_") or name in _NOT_A_VERB:
            continue
        obj = getattr(litellm, name, None)
        if not (inspect.isfunction(obj) or inspect.iscoroutinefunction(obj)):
            continue
        try:
            params = inspect.signature(obj).parameters
        except (TypeError, ValueError):
            continue
        var_kw = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
        if "api_key" in params or (
            var_kw and ("model" in params or "custom_llm_provider" in params)
        ):
            found.add(name)
    for name in list(found):
        twin = name[1:] if name.startswith("a") else f"a{name}"
        obj = getattr(litellm, twin, None)
        if twin not in _NOT_A_VERB and (
            inspect.isfunction(obj) or inspect.iscoroutinefunction(obj)
        ):
            found.add(twin)
    return frozenset(found)


_DERIVED_VERBS = _derive_litellm_verbs()

#: The litellm call verbs: the derived set and the floor.
_LITELLM_VERBS = _DERIVED_VERBS | _VERB_FLOOR
#: A bare call of one of these names counts even with no litellm import in the
#: module, because the name is litellm's own and a re-export can carry it.
_ASYNC_VERBS = frozenset(v for v in _LITELLM_VERBS if v.startswith("a"))


# ── The litellm submodule routes (task 4569, H-43d) ─────────────────────────
# A caller can reach a verb through a litellm submodule:
# ``litellm.anthropic.messages.acreate``, ``from litellm.google_genai import
# generate_content``, ``import litellm.main as lm``. Several of these names are
# not on ``litellm`` itself, so the top-level net above cannot see them.
#
# The scope. Each entry of the litellm package directory is classified below:
# a REQUEST API, or not, with its reason. A new entry fails
# ``test_every_litellm_entry_is_classified``. The PUBLIC FACE of an entry is
# its ``__init__``, its ``main`` and its ``dispatch`` module, and the same
# modules of each subpackage, down the tree. Every public function on the
# face of a request API must be a verb or a named non-verb (the complete-class
# net). The derivation rule of ``_derive_litellm_verbs`` reads the face of
# every other walked entry too, so a function there that takes a key must be
# classified as well.

#: The litellm entries that a caller sends a model request through. Each one
#: holds a verb on its face, or forwards to one.
_REQUEST_API_ENTRIES = frozenset({
    "main", "a2a_protocol", "anthropic_interface", "assistants", "batch_completion",
    "batches", "chat_completions", "compression", "containers", "evals", "files",
    "fine_tuning", "google_genai", "images", "interactions", "messages", "ocr",
    "passthrough", "rag", "realtime_api", "rerank_api", "responses", "sandbox",
    "search", "skills", "vector_store_files", "vector_stores", "videos",
})

#: The litellm entries that are not a request API, and why. Read a new one
#: before you add it here.
_NO_REQUEST_API: dict[str, str] = {
    "anthropic_beta_headers_manager": "maps Anthropic beta headers. No request.",
    "budget_manager": "keeps a local spend budget for each user. No request.",
    "caching": "cache backends. A caller sets litellm.cache, and calls no request here.",
    "completion_extras": "a responses-to-completion transform inside litellm.completion.",
    "constants": "constants and env readers. No request.",
    "cost_calculator": "prices a response from the local cost map. No request.",
    "endpoints": "the speech-to-completion bridge inside litellm.speech. No public face.",
    "exceptions": "exception classes. No request.",
    "experimental_mcp_client": "calls the tools of an MCP server. No model provider key.",
    "models": "the database models of the LiteLLM Proxy. No request.",
    "router": "the Router class, a verb in _VERB_FLOOR. Its other functions help the Router.",
    "scheduler": "orders the queued requests of the Router. It sends none itself.",
    "setup_wizard": "an interactive setup tool. Its check_valid_key is the utils verb.",
    "timeout": "a timeout decorator. No request.",
    "utils": "about 150 helpers. Its request functions are named in _SUBMODULE_VERBS.",
    # Not walked: deep internal trees. Importing their faces loads hundreds of
    # modules. ADVISORY (R7): see the module docstring. A direct call into
    # ``llms`` or ``litellm_core_utils`` can read the env key, and this fence
    # does not see it.
    "integrations": "logging and guardrail callbacks. Not walked.",
    "litellm_core_utils": (
        "the internal helpers of the verbs. ADVISORY: a direct call of a helper can "
        "read the env key, and this fence does not see it. Not walked."),
    "llms": (
        "the provider handlers. ADVISORY: a direct call of a handler or a ModelInfo "
        "method can read the env key, and this fence does not see it. Not walked."),
    "proxy": "the LiteLLM Proxy server, which D58.3 does not adopt. Not walked.",
    "proxy_auth": "the auth of the LiteLLM Proxy. Not walked.",
    "repositories": "the database repositories of the LiteLLM Proxy. Not walked.",
    "router_strategy": "the routing strategies of the Router. Not walked.",
    "router_utils": "the internals of the Router. Not walked.",
    "rust_bridge": "the native call path of the verbs. Not walked.",
    "secret_managers": "read a secret from a vault. No model request. Not walked.",
    "types": "type definitions. Not walked.",
}
_NOT_WALKED = frozenset(k for k, why in _NO_REQUEST_API.items() if why.endswith("Not walked."))

#: The verbs on a litellm submodule face whose names are not litellm verbs at
#: the top. Classified 2026-12-01 (task 4569) on litellm 1.103.0.
_SUBMODULE_VERBS = frozenset({
    # anthropic_interface.messages (also ``litellm.anthropic.messages``).
    "create", "acreate",
    # google_genai.
    "generate_content", "generate_content_stream", "agenerate_content_stream",
    # interactions, interactions.agents, vector_stores and vector_store_files:
    # CRUD calls on the provider API, each with the key of the call.
    "get", "aget", "list", "alist", "delete", "adelete", "update", "aupdate",
    "retrieve", "aretrieve", "cancel", "acancel", "list_versions", "alist_versions",
    "retrieve_content", "aretrieve_content",
    # interactions.main: polls the provider with the kwargs of the create call.
    "maybe_schedule_background_interaction_cost_polling",
    # containers.
    "retrieve_container_file", "aretrieve_container_file",
    "retrieve_container_file_content", "aretrieve_container_file_content",
    "delete_container_file", "adelete_container_file",
    # evals.
    "update_eval", "aupdate_eval",
    # rag: forward to ingest and aingest.
    "rag_ingest", "arag_ingest",
    # compression.scoring: calls litellm.embedding with the params it gets.
    "embedding_score_messages",
    # a2a_protocol: a message can go through the completion bridge.
    "send_message", "asend_message", "asend_message_streaming",
    # utils. acreate forwards to acompletion. valid_model sends a completion
    # with no key. check_valid_key and get_valid_models take the key.
    "valid_model", "check_valid_key", "get_valid_models",
})

#: The public functions on a litellm submodule face that send no request with
#: a model provider key.
_SUBMODULE_NOT_A_VERB = frozenset({
    # The dispatch helpers of chat_completions, messages, ocr and responses:
    # they bind a signature or call a hook.
    "bind", "call_hook", "optional_bool", "optional_mapping", "optional_sequence",
    "optional_str", "signature",
    # Map a request, a provider or an ID. No request.
    "decode_managed_container_id_for_request", "get_provider_interactions_api_config",
    "get_provider_agents_api_config", "parse_ocr_request_format", "get_ingestion_class",
    "is_vertex_speech_to_text_model", "vertex_realtime_config",
    "azure_realtime_protocol_for_client", "get_shared_realtime_ssl_context",
    "infer_openai_data_residency", "vector_store_request_metadata",
    # Build or read local values: a log entry, a tool, a file ID, a cost, a score.
    "build_code_interpreter_log_outputs", "build_web_search_call",
    "update_responses_input_with_model_file_ids",
    "update_responses_tools_with_model_file_ids", "vector_store_search_cost",
    "search_provider_cost_per_query", "extract_text_from_pdf", "bm25_score_messages",
    "mock_vector_store_create_response", "mock_vector_store_search_response",
    # Fetch an identity token from Azure AD or Google. No model request.
    "get_azure_ad_token", "vertex_access_token_resolver",
    # utils.client, the decorator, under another name.
    "wrapper_client",
    # Re-uses the stored context of a poll that a keyed create call started.
    "maybe_settle_background_interaction_before_delete",
    # a2a_protocol: fetch an agent card from an A2A server. No provider key.
    "create_a2a_client", "aget_agent_card",
})

#: The names that a call through a litellm module counts as a verb.
_ROUTE_VERBS = _LITELLM_VERBS | _SUBMODULE_VERBS
#: The names that count on ANY attribute chain rooted at litellm, also one that
#: the installed litellm cannot resolve to a module.
_CHAIN_VERBS = _LITELLM_VERBS | {"create", "acreate"}
#: A class verb is a type too. Passed as a value, it is a type check.
_CLASS_VERBS = frozenset({"Router"})
#: Every classified name, at the top and on a submodule face.
_ALL_VERBS = _ROUTE_VERBS
_ALL_NOT_A_VERB = _NOT_A_VERB | _SUBMODULE_NOT_A_VERB


@cache
def _is_litellm_module(dotted: str) -> bool:
    """Whether *dotted* (``litellm.x.y``) names a module of the installed litellm.

    An attribute of the module counts (``litellm.anthropic`` is
    ``litellm.anthropic_interface``). So does a submodule that nothing has
    imported yet. A dict such as ``litellm.model_cost`` does not.
    """
    import importlib

    import litellm

    obj: Any = litellm
    parts = dotted.split(".")
    if parts[0] != "litellm":
        return False
    for i, part in enumerate(parts[1:], start=2):
        try:  # litellm loads many names lazily, and a lazy load can raise
            nxt = getattr(obj, part, None)
        except Exception:  # such a name is not a module
            nxt = None
        if not isinstance(nxt, types.ModuleType):
            try:
                nxt = importlib.import_module(".".join(parts[:i]))
            except Exception:  # a module that cannot import is not one
                return False
        obj = nxt
    return True


class _Aliases:
    """The local names that a module binds to ``os``, ``environ`` and litellm."""

    def __init__(self, tree: ast.AST) -> None:
        self.os: set[str] = {"os"}
        self.environ: set[str] = set()
        self.putenv: set[str] = set()
        # A local name → the litellm module it names (task 4569: any
        # ``litellm.*`` module, not only litellm itself).
        self.modules: dict[str, str] = {"litellm": "litellm"}
        self.verbs: dict[str, str] = {}  # a local name → the litellm verb
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".", 1)[0]
                    if a.name == "os" and a.asname:
                        self.os.add(a.asname)
                    if top == "litellm" and a.asname:  # `import litellm.main as lm`
                        self.modules[a.asname] = a.name
                    if top == "litellm" and not a.asname:
                        self.modules["litellm"] = "litellm"
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                for a in node.names:
                    local = a.asname or a.name
                    if node.module == "os" and a.name == "environ":
                        self.environ.add(local)
                    if node.module == "os" and a.name == "putenv":
                        self.putenv.add(local)
                    module = node.module or ""
                    if module != "litellm" and not module.startswith("litellm."):
                        continue
                    if a.name in _ROUTE_VERBS:
                        self.verbs[local] = a.name
                    elif _is_litellm_module(f"{module}.{a.name}"):
                        # `from litellm.anthropic_interface import messages`
                        self.modules[local] = f"{module}.{a.name}"

    def module_of(self, node: ast.AST) -> str | None:
        """The litellm module that *node* names, or ``None``.

        A local alias names its module even when the installed litellm cannot
        import it. An attribute chain names a module only when it resolves.
        """
        if isinstance(node, ast.Name):
            return self.modules.get(node.id)
        if isinstance(node, ast.Attribute):
            base = self.module_of(node.value)
            if base is not None and _is_litellm_module(f"{base}.{node.attr}"):
                return f"{base}.{node.attr}"
        return None

    def rooted(self, node: ast.AST) -> bool:
        """Whether *node* is an attribute chain whose root is a litellm alias."""
        while isinstance(node, ast.Attribute):
            node = node.value
        return isinstance(node, ast.Name) and node.id in self.modules

    def attr_verb(self, f: ast.AST) -> str | None:
        """The verb of ``<litellm module>.x`` or of ``litellm.<chain>.x``."""
        if not isinstance(f, ast.Attribute):
            return None
        if f.attr in _ROUTE_VERBS and self.module_of(f.value) is not None:
            return f.attr
        if f.attr in _CHAIN_VERBS and self.rooted(f.value):
            return f.attr
        return None

    def value_verb(self, v: ast.AST) -> str | None:
        """The verb that *v* evaluates to: ``getattr(litellm, 'x')`` or ``litellm.x``."""
        verb = _getattr_verb(v, self)
        return verb if verb is not None else self.attr_verb(v)

    def ref_verb(self, v: ast.AST) -> str | None:
        """The verb that a value *v* names without a call (task 4569, P3)."""
        if isinstance(v, ast.Starred):
            v = v.value
        if isinstance(v, ast.Name):
            verb = self.verbs.get(v.id) or (v.id if v.id in _ASYNC_VERBS else None)
        else:
            verb = self.value_verb(v)
        return None if verb in _CLASS_VERBS else verb

    def bind_verb_names(self, tree: ast.AST) -> None:
        """Local names bound to a verb: ``fn = getattr(litellm, 'x')`` or ``fn = litellm.x``.

        Task 4382 (H-43b), review rounds 1 and 2. ``fn = getattr(litellm, v)``
        with a name that is not a constant binds ``<dynamic>``. A walrus
        (``fn := ...``) and a tuple unpack (``fn, g = getattr(...), None``)
        bind too.
        """
        for node in ast.walk(tree):
            pairs: list[tuple[ast.AST, ast.AST]] = []
            if isinstance(node, ast.Assign):
                pairs = [(t, node.value) for t in node.targets]
            elif isinstance(node, ast.NamedExpr) or (
                isinstance(node, ast.AnnAssign) and node.value is not None
            ):
                pairs = [(node.target, node.value)]
            for target, value in pairs:
                if (isinstance(target, ast.Tuple | ast.List)
                        and isinstance(value, ast.Tuple | ast.List)
                        and len(target.elts) == len(value.elts)):
                    pairs_in = list(zip(target.elts, value.elts, strict=True))
                else:
                    pairs_in = [(target, value)]
                for t, v in pairs_in:
                    verb = self.value_verb(v)
                    if verb is not None and isinstance(t, ast.Name):
                        self.verbs[t.id] = verb

    def is_environ(self, node: ast.AST) -> bool:
        if isinstance(node, ast.Name):
            return node.id in self.environ
        return (
            isinstance(node, ast.Attribute) and node.attr == "environ"
            and isinstance(node.value, ast.Name) and node.value.id in self.os
        )

    def is_litellm(self, node: ast.AST) -> bool:
        """Whether *node* names a litellm module: litellm itself or a submodule."""
        return self.module_of(node) is not None


def _is_env_write(node: ast.AST, al: _Aliases) -> bool:
    """One env write: a subscript or ``|=`` on ``environ``, a mutating method,
    or ``putenv``, through any alias."""
    targets: list[ast.AST] = []
    if isinstance(node, ast.Assign):
        targets = list(node.targets)
    elif isinstance(node, ast.AugAssign | ast.AnnAssign):
        targets = [node.target]
    for t in targets:
        if al.is_environ(t):  # `os.environ |= d`, or a rebind
            return True
        if isinstance(t, ast.Subscript) and al.is_environ(t.value):
            return True
    if isinstance(node, ast.Call):
        f = node.func
        if isinstance(f, ast.Attribute):
            if f.attr in {"update", "setdefault", "__setitem__", "__ior__"} and al.is_environ(f.value):
                return True
            if f.attr == "putenv" and isinstance(f.value, ast.Name) and f.value.id in al.os:
                return True
        if isinstance(f, ast.Name) and f.id in al.putenv:
            return True
    return False


def _owners(tree: ast.AST) -> dict[int, str]:
    """``id(node)`` → the name of its innermost function."""
    owner: dict[int, str] = {}
    for fn in ast.walk(tree):  # outer functions come first, so inner ones win
        if isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
            for node in ast.walk(fn):
                owner[id(node)] = fn.name
    return owner


def _env_write_sites(tree: ast.AST) -> dict[str, int]:
    """The innermost function name (or ``<module>``) → its count of env writes."""
    al = _Aliases(tree)
    owner = _owners(tree)
    counts: dict[str, int] = {}
    for node in ast.walk(tree):
        if _is_env_write(node, al):
            name = owner.get(id(node), "<module>")
            counts[name] = counts.get(name, 0) + 1
    return counts


def _is_key_attr(attr: str) -> bool:
    return "key" in attr.lower()


def _litellm_key_writes(tree: ast.AST) -> list[int]:
    """``<litellm alias>.<x>key = v`` (any assign form) and ``setattr(<alias>, ...)``."""
    al = _Aliases(tree)
    hits: list[int] = []
    for node in ast.walk(tree):
        targets: list[ast.AST] = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, ast.AugAssign | ast.AnnAssign):
            targets = [node.target]
        for t in targets:
            if isinstance(t, ast.Attribute) and al.is_litellm(t.value) and _is_key_attr(t.attr):
                hits.append(node.lineno)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "setattr" and node.args and al.is_litellm(node.args[0])):
            hits.append(node.lineno)
    return sorted(set(hits))


@cache
def _scan() -> tuple[dict[tuple[str, str], int], dict[str, list[int]]]:
    env: dict[tuple[str, str], int] = {}
    lit: dict[str, list[int]] = {}
    for path in _files():
        source = _read(path)
        # Cheap text filters first. They name no alias, so no alias escapes.
        has_env = "environ" in source or "putenv" in source
        has_lit = "litellm" in source
        if not (has_env or has_lit):
            continue
        tree = ast.parse(source)
        rel = path.relative_to(ROOT).as_posix()
        if has_env:
            for fn, n in _env_write_sites(tree).items():
                env[(rel, fn)] = n
        if has_lit:
            lines = _litellm_key_writes(tree)
            if lines:
                lit[rel] = lines
    return env, lit


class TestNoProcessGlobalProviderKeyWrite:
    def test_every_os_environ_write_is_a_named_site(self) -> None:
        env, _ = _scan()
        pinned = {site: n for site, (n, _why) in _ENV_WRITE_SITES.items()}
        assert env == pinned, (
            f"the os.environ write sites moved. Measured {sorted(env.items())}. "
            "D58.2: a provider key travels per call "
            "(acb_llm.client.call_credentials), never through the env. Name a "
            "new site in _ENV_WRITE_SITES only with its reason, and never for "
            "a provider key."
        )

    def test_the_key_store_writes_no_provider_key_into_the_env(self) -> None:
        env, _ = _scan()
        key_store = {fn for (rel, fn) in env if rel.endswith("acb_llm/key_store.py")}
        assert key_store == {"configure_integrations"}, key_store

    def test_no_module_sets_a_litellm_key_global(self) -> None:
        _, lit = _scan()
        assert lit == {}, (
            f"a module sets a litellm key global: {lit}. Every caller in the "
            "process would send that key. Pass api_key per call (D58.2)."
        )

    def test_the_scan_sees_the_original_writes(self) -> None:
        """The two lines that H-43 named. The scan must flag both shapes."""
        source = "\n".join([
            "import os",
            "import litellm as _litellm",
            "def configure_litellm(self):",
            "    _provider_config = {'openai': ('api_key', 'OPENAI_API_KEY')}",
            "    for provider, key in {}.items():",
            "        litellm_attr, env_var = _provider_config[provider]",
            "        setattr(_litellm, litellm_attr, key)",
            "        os.environ[env_var] = key",
        ])
        tree = ast.parse(source)
        assert _env_write_sites(tree) == {"configure_litellm": 1}
        assert _litellm_key_writes(tree) == [7]

    @pytest.mark.parametrize("source", [
        pytest.param("from os import environ\ndef f(k, v):\n    environ[k] = v", id="from-os-import-environ"),
        pytest.param("from os import environ as e\ndef f(d):\n    e.update(d)", id="environ-alias-update"),
        pytest.param("import os as o\ndef f(k, v):\n    o.environ[k] = v", id="import-os-as"),
        pytest.param("import os\ndef f(d):\n    os.environ |= d", id="ior"),
        pytest.param("import os\ndef f(d):\n    os.environ.update(d)", id="update"),
        pytest.param("import os\ndef f(k, v):\n    os.environ.setdefault(k, v)", id="setdefault"),
        pytest.param("import os\ndef f(k, v):\n    os.environ.__setitem__(k, v)", id="setitem"),
        pytest.param("import os\ndef f(k, v):\n    os.putenv(k, v)", id="putenv"),
        pytest.param("from os import putenv\ndef f(k, v):\n    putenv(k, v)", id="from-os-import-putenv"),
        pytest.param("import os.path\ndef f(k, v):\n    os.environ[k] = v", id="import-os-path"),
    ])
    def test_the_env_scan_sees_each_shape(self, source: str) -> None:
        assert "environ" in source or "putenv" in source, "the text filter skips it"
        assert _env_write_sites(ast.parse(source)) == {"f": 1}

    @pytest.mark.parametrize("source", [
        pytest.param("import os\ndef f(k):\n    return os.environ.get(k)", id="a-read"),
        pytest.param("environ = {}\ndef f(k, v):\n    environ[k] = v", id="a-local-dict"),
    ])
    def test_the_env_scan_ignores_a_read(self, source: str) -> None:
        assert _env_write_sites(ast.parse(source)) == {}

    @pytest.mark.parametrize("source", [
        pytest.param("import litellm as ll\nll.api_key = 'x'", id="alias-api-key"),
        pytest.param("import litellm\nlitellm.deepgram_api_key = 'x'", id="provider-api-key"),
        pytest.param("import litellm\nlitellm.anthropic_key = 'x'", id="any-key-attr"),
        pytest.param("import litellm\nlitellm.openai_key += 'x'", id="augassign"),
        pytest.param("import litellm\nsetattr(litellm, 'api_key', 'x')", id="setattr"),
        pytest.param("import litellm as _l\ndef f(a, k):\n    setattr(_l, a, k)", id="setattr-alias"),
    ])
    def test_the_litellm_global_scan_sees_each_shape(self, source: str) -> None:
        assert "litellm" in source, "the text filter skips it"
        assert len(_litellm_key_writes(ast.parse(source))) == 1

    @pytest.mark.parametrize("source", [
        pytest.param("import litellm\nlitellm.drop_params = True", id="drop-params"),
        pytest.param("import litellm\nlitellm.suppress_debug_info = True", id="debug-info"),
        pytest.param("import litellm\nk = litellm.api_key", id="a-read"),
    ])
    def test_the_litellm_global_scan_ignores_a_setting(self, source: str) -> None:
        assert _litellm_key_writes(ast.parse(source)) == []


# ── Each litellm call names its own key ─────────────────────────────────────

_VERB_TREES = ("apps", "packages", "scripts")
#: The Router passes ``call_kwargs["api_key"]`` itself (D58.1). It is the model.
_VERB_EXEMPT = ("apps/services/customer_console/",)
#: The functions whose dict answer a call merges as its credentials.
_CRED_FUNCS = frozenset({"call_credentials"})


def _func_name(f: ast.AST) -> str | None:
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return None


def _is_cred_call(node: ast.AST | None) -> bool:
    if isinstance(node, ast.Await):
        node = node.value
    return isinstance(node, ast.Call) and _func_name(node.func) in _CRED_FUNCS


def _getattr_verb(f: ast.AST, al: _Aliases) -> str | None:
    """The verb of ``getattr(<litellm alias>, <name>)``, the callee of a call.

    Task 4382 (H-43b). A constant name counts when it is a verb. A name that
    is not a constant counts as ``<dynamic>``, because it can be any verb.
    """
    if not (isinstance(f, ast.Call) and isinstance(f.func, ast.Name)
            and f.func.id == "getattr" and len(f.args) >= 2
            and al.is_litellm(f.args[0])):
        return None
    name = f.args[1]
    if isinstance(name, ast.Constant):
        return name.value if name.value in _ROUTE_VERBS else None
    return "<dynamic>"


def _verb_name(call: ast.Call, al: _Aliases) -> str | None:
    f = call.func
    if isinstance(f, ast.NamedExpr):  # `(fn := getattr(litellm, "x"))(...)`
        f = f.value
    got = _getattr_verb(f, al)
    if got is not None:
        return got
    if isinstance(f, ast.Name):
        if f.id in al.verbs:
            return al.verbs[f.id]
        if f.id in _ASYNC_VERBS:
            return f.id
    return al.attr_verb(f)


def _cred_names(fn: ast.AST) -> set[str]:
    """The dicts in *fn* that hold the answer of ``call_credentials``.

    ``creds = await call_credentials(...)`` names ``creds``, and
    ``extra.update(await call_credentials(...))`` names ``extra``.
    """
    names: set[str] = set()
    for n in ast.walk(fn):
        if isinstance(n, ast.Assign) and _is_cred_call(n.value):
            names.update(t.id for t in n.targets if isinstance(t, ast.Name))
        if isinstance(n, ast.AnnAssign) and _is_cred_call(n.value) and isinstance(n.target, ast.Name):
            names.add(n.target.id)
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and n.func.attr == "update" and isinstance(n.func.value, ast.Name)
                and n.args and _is_cred_call(n.args[0])):
            names.add(n.func.value.id)
    return names


def _unkeyed_verb_calls(tree: ast.AST) -> list[int]:
    """Lines of a litellm verb call that merges no key into the call itself.

    A call is keyed when it passes ``api_key=`` (not ``None``) itself, or when
    it spreads ``**X`` where X is ``call_credentials(...)``, or a name that an
    enclosing function assigned from it or ``.update``-d with it. A function
    that calls ``call_credentials`` and drops the answer is NOT keyed.
    """
    al = _Aliases(tree)
    al.bind_verb_names(tree)
    parent: dict[int, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent[id(child)] = node
    hits: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if _verb_name(node, al) is None and _passed_verb(node, al) is None:
            continue
        if not _is_keyed(node, parent):
            hits.append(node.lineno)
    return hits


def _passed_verb(call: ast.Call, al: _Aliases) -> str | None:
    """A verb that *call* takes as an argument value, not as its callee.

    Task 4569 (H-43d), P3. ``asyncify(litellm.completion)`` and
    ``to_thread(litellm.completion, model=m)`` call the verb later. The fence
    then reads the keys of the call that takes the verb: ``partial(verb,
    api_key=k)`` and ``to_thread(verb, model=m, **creds)`` are keyed.
    ``asyncify(verb)(api_key=k)`` is not, so bind the key where you pass the
    verb.
    """
    values = [*call.args, *(k.value for k in call.keywords if k.arg is not None)]
    for v in values:
        verb = al.ref_verb(v)
        if verb is not None:
            return verb
    return None


def _is_keyed(call: ast.Call, parent: dict[int, ast.AST]) -> bool:
    """Whether *call* merges a key: ``api_key=`` (not ``None``) or ``**creds``."""
    if any(
        k.arg == "api_key" and not (isinstance(k.value, ast.Constant) and k.value.value is None)
        for k in call.keywords
    ):
        return True
    spread = [k.value for k in call.keywords if k.arg is None]
    if any(_is_cred_call(v) for v in spread):
        return True
    names: set[str] = set()
    cur: ast.AST = call
    while id(cur) in parent:
        cur = parent[id(cur)]
        if isinstance(cur, ast.FunctionDef | ast.AsyncFunctionDef):
            names |= _cred_names(cur)
    return any(isinstance(v, ast.Name) and v.id in names for v in spread)


@cache
def _verb_scan() -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    for path in _files(_VERB_TREES):
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith(_VERB_EXEMPT):
            continue
        source = _read(path)
        if "litellm" not in source and not any(v in source for v in _ASYNC_VERBS):
            continue
        lines = _unkeyed_verb_calls(ast.parse(source))
        if lines:
            found[rel] = lines
    return found


class TestEveryLitellmCallNamesItsKey:
    def test_no_litellm_call_leans_on_a_process_global_key(self) -> None:
        found = _verb_scan()
        assert found == {}, (
            f"a litellm call names no key: {found}. With no api_key, litellm "
            "reads a process-global env var for every caller. Merge "
            "`await acb_llm.client.call_credentials(model, kwargs)` into the "
            "call, or pass api_key= yourself (D58.2). A verb that you pass as a "
            "value takes its key where you pass it: `partial(verb, **creds)`."
        )

    @pytest.mark.parametrize("verb", sorted(_LITELLM_VERBS))
    def test_each_verb_is_seen_through_litellm_and_an_alias(self, verb: str) -> None:
        for source in (
            f"import litellm\nasync def f(m):\n    return litellm.{verb}(model=m)",
            f"import litellm as ll\nasync def f(m):\n    return ll.{verb}(model=m)",
            f"from litellm import {verb} as x\nasync def f(m):\n    return x(model=m)",
            f"from litellm import {verb}\nasync def f(m):\n    return {verb}(model=m)",
            f"import litellm\nasync def f(m):\n    return getattr(litellm, '{verb}')(model=m)",
            f"import litellm as ll\nasync def f(m):\n    return getattr(ll, '{verb}')(model=m)",
            # Task 4569 (H-43d): the same verb through a litellm submodule.
            f"import litellm\nasync def f(m):\n    return litellm.main.{verb}(model=m)",
            f"import litellm.main as lm\nasync def f(m):\n    return lm.{verb}(model=m)",
            f"from litellm.main import {verb} as x\nasync def f(m):\n    return x(model=m)",
        ):
            assert _unkeyed_verb_calls(ast.parse(source)) == [3], source

    @pytest.mark.parametrize("source", [
        pytest.param(
            "import litellm\nasync def f(m, v):\n    return await getattr(litellm, v)(model=m)",
            id="getattr-dynamic-name"),
        pytest.param(
            "import litellm\nasync def f(m):\n    fn = getattr(litellm, 'acompletion')\n"
            "    return await fn(model=m)",
            id="getattr-into-a-local-name"),
        pytest.param(
            "import litellm\nasync def f(m, v):\n    fn = getattr(litellm, v)\n"
            "    return await fn(model=m)",
            id="getattr-dynamic-into-a-local-name"),
        pytest.param(
            "import litellm as ll\nasync def f(m):\n    fn = ll.arerank\n"
            "    return await fn(model=m)",
            id="attribute-into-a-local-name"),
        pytest.param(
            "import litellm\nasync def f(m):\n"
            "    return await (fn := getattr(litellm, 'acompletion'))(model=m)",
            id="walrus-called-at-once"),
        pytest.param(
            "import litellm\nasync def f(m):\n"
            "    if (fn := getattr(litellm, 'acompletion')):\n        return await fn(model=m)",
            id="walrus-then-a-local-name"),
        pytest.param(
            "import litellm\nasync def f(m):\n    fn, g = getattr(litellm, 'acompletion'), None\n"
            "    return await fn(model=m)",
            id="tuple-unpack"),
        pytest.param(
            "import litellm\nasync def f(m):\n    return await getattr(litellm, 'arerank')(model=m, api_key=None)",
            id="getattr-api-key-none"),
    ])
    def test_a_getattr_call_shape_is_seen(self, source: str) -> None:
        assert len(_unkeyed_verb_calls(ast.parse(source))) == 1

    @pytest.mark.parametrize("source", [
        pytest.param(
            "import litellm\nasync def f(m, k):\n    return await getattr(litellm, 'arerank')(model=m, api_key=k)",
            id="getattr-keyed"),
        pytest.param(
            "import litellm\nasync def f(m, k):\n    fn = getattr(litellm, 'acompletion')\n"
            "    return await fn(model=m, api_key=k)",
            id="getattr-local-name-keyed"),
        pytest.param(
            "import litellm\nasync def f(m):\n    return getattr(litellm, 'get_llm_provider')(m)",
            id="getattr-not-a-verb"),
        pytest.param(
            "import litellm\ncost = getattr(litellm, 'model_cost', None)",
            id="getattr-not-called"),
    ])
    def test_a_getattr_that_is_not_an_unkeyed_verb_passes(self, source: str) -> None:
        assert _unkeyed_verb_calls(ast.parse(source)) == []

    def test_the_derived_set_holds_every_family(self) -> None:
        """The derivation from litellm finds the families a hand list missed.

        Review round 1 of task 4382 named each of these. The floor alone
        cannot be a subset test: some floor verbs take ``*args, **kwargs``
        only, so the derivation sees them through their twin or not at all.
        """
        named = {
            "anthropic_messages", "agenerate_content", "video_generation",
            "avideo_generation", "search", "asearch",
            "acreate_batch", "allm_passthrough_route", "acreate_file",
            "acreate_fine_tuning_job", "acreate_assistants",
            "avector_store_file_create", "acreate_realtime_client_secret",
            "aembedding", "atranscription",
        }
        assert _DERIVED_VERBS, "the derivation found no litellm verb"
        missing = sorted(named - _DERIVED_VERBS)
        assert missing == [], f"the derivation lost {missing}"
        # `ocr` and `aocr` take `*args, **kwargs` only, so the floor holds them.
        assert {"ocr", "aocr"} <= _VERB_FLOOR
        assert _VERB_FLOOR <= _LITELLM_VERBS
        assert not (_NOT_A_VERB & _LITELLM_VERBS)

    def test_every_public_litellm_function_is_classified(self) -> None:
        """The complete-class net (review round 3).

        Each public function that a litellm module defines must be a verb
        (derived or in the floor) or a named non-verb. A shape of a key that
        the derivation cannot see then needs no second guess: a new litellm
        function fails here until a reviewer reads it and classifies it. A
        function re-exported from another package is not litellm's own.
        """
        import inspect
        import warnings

        import litellm

        _load_lazy_litellm_names()
        own: set[str] = set()
        for name in dir(litellm):
            if name.startswith("_"):
                continue
            obj = getattr(litellm, name, None)
            if not (inspect.isfunction(obj) or inspect.iscoroutinefunction(obj)):
                continue
            module = getattr(obj, "__module__", "") or ""
            if module == "litellm" or module.startswith("litellm."):
                own.add(name)
        assert len(own) > 100, f"the scan found {len(own)} litellm functions, so it checks little"
        # A name that litellm loads lazily from a submodule face can be a
        # submodule name too (``acreate``, task 4569).
        unclassified = sorted(own - _ALL_VERBS - _ALL_NOT_A_VERB)
        assert unclassified == [], (
            f"public litellm functions in no set: {unclassified}. Read each one. "
            "Add one that can send a provider key to _VERB_FLOOR, and one that "
            "sends no request to _NOT_A_VERB, in its group."
        )
        gone = sorted(n for n in _NOT_A_VERB if not hasattr(litellm, n))
        if gone:  # a removed helper is harmless. Drop it from the set.
            warnings.warn(f"_NOT_A_VERB names a function litellm no longer has: {gone}", stacklevel=1)

    @pytest.mark.parametrize("verb", sorted(_LITELLM_VERBS))
    def test_each_verb_is_a_real_litellm_name(self, verb: str) -> None:
        """A misspelt verb would guard nothing, so each one must exist."""
        import litellm

        assert hasattr(litellm, verb), f"litellm has no {verb!r}"

    @pytest.mark.parametrize("source", [
        pytest.param(
            "from litellm import acompletion\nasync def f(m):\n"
            "    await call_credentials(m)\n    return await acompletion(model=m)",
            id="answer-dropped"),
        pytest.param(
            "from litellm import acompletion\nasync def f(m):\n"
            "    creds = await call_credentials(m)\n    return await acompletion(model=m)",
            id="answer-not-merged"),
        pytest.param(
            "from litellm import acompletion\nasync def f(m, extra):\n"
            "    creds = await call_credentials(m)\n    return await acompletion(model=m, **extra)",
            id="another-dict-merged"),
        pytest.param(
            "from litellm import acompletion\nasync def f(m):\n"
            "    return await acompletion(model=m, api_key=None)",
            id="api-key-none"),
    ])
    def test_a_call_that_does_not_merge_its_key_is_seen(self, source: str) -> None:
        assert len(_unkeyed_verb_calls(ast.parse(source))) == 1

    @pytest.mark.parametrize("source", [
        pytest.param(
            "from litellm import acompletion\nasync def f(m):\n"
            "    creds = await call_credentials(m)\n    return await acompletion(model=m, **creds)",
            id="spread-name"),
        pytest.param(
            "from litellm import acompletion\nasync def f(m):\n"
            "    return await acompletion(model=m, **(await call_credentials(m)))",
            id="spread-inline"),
        pytest.param(
            "import litellm\nasync def f(m, extra):\n"
            "    extra.update(await call_credentials(m, extra))\n"
            "    return await litellm.atranscription(model=m, **extra)",
            id="update-then-spread"),
        pytest.param(
            "from litellm import acompletion\nasync def outer(m):\n    common = {'model': m}\n"
            "    common.update(await call_credentials(m, common))\n"
            "    async def gen():\n        return await acompletion(**common)\n    return gen",
            id="nested-function"),
        pytest.param(
            "import litellm\nasync def f(m, k):\n    return await litellm.aembedding(model=m, api_key=k)",
            id="api-key-kwarg"),
    ])
    def test_a_keyed_call_passes(self, source: str) -> None:
        assert _unkeyed_verb_calls(ast.parse(source)) == []


# ── The litellm submodule routes and a verb passed as a value (task 4569) ───


def _litellm_dir() -> Path:
    import litellm

    return Path(litellm.__file__).resolve().parent


def _litellm_entries() -> set[str]:
    """Each module or package directly under the litellm package directory.

    A directory counts when it holds Python code, also with no ``__init__``
    (a namespace package such as ``litellm/assistants``).
    """
    out: set[str] = set()
    for p in _litellm_dir().iterdir():
        if p.name.startswith(("_", ".")):
            continue
        if p.is_file() and p.suffix == ".py":
            out.add(p.stem)
        elif p.is_dir() and any(p.rglob("*.py")):
            out.add(p.name)
    return out


def _face_files(path: Path, dotted: str) -> list[tuple[str, Path]]:
    """The face of *path*: its ``__init__``, ``main`` and ``dispatch``, down the tree."""
    if path.is_file():
        return [(dotted, path)]
    out: list[tuple[str, Path]] = []
    for stem in ("__init__", "main", "dispatch"):
        f = path / f"{stem}.py"
        if f.exists():
            out.append((dotted if stem == "__init__" else f"{dotted}.{stem}", f))
    for child in sorted(path.iterdir()):
        if (child.is_dir() and not child.name.startswith(("_", "."))
                and ((child / "__init__.py").exists() or (child / "main.py").exists())):
            out.extend(_face_files(child, f"{dotted}.{child.name}"))
    return out


def _takes_a_key(params: list[str], var_kw: bool) -> bool:
    """The derivation rule of ``_derive_litellm_verbs``, on one signature."""
    return "api_key" in params or (var_kw and ("model" in params or "custom_llm_provider" in params))


def _face_functions(dotted: str, path: Path) -> dict[str, bool]:
    """The public litellm functions of one face module → whether one takes a key.

    An importable module gives its ``dir()``, re-exports included. A module
    that cannot import (``a2a_protocol`` needs the a2a SDK) gives the public
    functions that its source defines, so it is classified all the same.
    """
    import importlib
    import inspect

    try:
        mod = importlib.import_module(dotted)
    except Exception:  # a module that cannot import: read its source
        tree = ast.parse(_read(path))
        out: dict[str, bool] = {}
        for n in tree.body:
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and not n.name.startswith("_"):
                names = [a.arg for a in (*n.args.posonlyargs, *n.args.args, *n.args.kwonlyargs)]
                out[n.name] = _takes_a_key(names, n.args.kwarg is not None)
        return out
    out = {}
    for name in dir(mod):
        if name.startswith("_"):
            continue
        obj = getattr(mod, name, None)
        if not (inspect.isfunction(obj) or inspect.iscoroutinefunction(obj)):
            continue
        if not (getattr(obj, "__module__", "") or "").startswith("litellm"):
            continue
        try:
            params = inspect.signature(obj).parameters
        except (TypeError, ValueError):
            out[name] = False
            continue
        var_kw = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
        out[name] = _takes_a_key(list(params), var_kw)
    return out


@cache
def _faces() -> dict[str, dict[str, dict[str, bool]]]:
    """Each walked litellm entry → its face modules → their public functions."""
    import warnings

    root = _litellm_dir()
    out: dict[str, dict[str, dict[str, bool]]] = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for entry in sorted(_litellm_entries() - _NOT_WALKED):
            path = root / entry if (root / entry).is_dir() else root / f"{entry}.py"
            out[entry] = {
                dotted: _face_functions(dotted, f)
                for dotted, f in _face_files(path, f"litellm.{entry}")
            }
    return out



class TestTheSubmoduleRoutes:
    """Task 4569 (H-43d), P2: a verb through a litellm submodule names its key."""

    @pytest.mark.parametrize("source", [
        pytest.param(
            "import litellm\nasync def f(m):\n    return await litellm.anthropic.messages.acreate(model=m)",
            id="anthropic-alias-chain"),
        pytest.param(
            "import litellm\nasync def f(m):\n"
            "    return await litellm.anthropic_interface.messages.create(model=m)",
            id="anthropic-interface-chain"),
        pytest.param(
            "from litellm.anthropic_interface.messages import acreate\n"
            "async def f(m):\n    return await acreate(model=m)",
            id="from-anthropic-messages-import-acreate"),
        pytest.param(
            "from litellm.anthropic_interface import messages\n"
            "async def f(m):\n    return await messages.acreate(model=m)",
            id="from-anthropic-interface-import-messages"),
        pytest.param(
            "from litellm import anthropic\nasync def f(m):\n    return anthropic.messages.create(model=m)",
            id="from-litellm-import-anthropic"),
        pytest.param(
            "import litellm\nasync def f(m):\n    return await litellm.google_genai.agenerate_content(model=m)",
            id="google-genai-chain"),
        pytest.param(
            "from litellm.google_genai import generate_content_stream as g\n"
            "def f(m):\n    return g(model=m)",
            id="from-google-genai-import"),
        pytest.param(
            "import litellm.main as lm\nasync def f(m):\n    return await lm.acompletion(model=m)",
            id="import-litellm-main-as"),
        pytest.param(
            "import litellm.interactions as ix\nasync def f(m, i):\n    return await ix.aget(i, model=m)",
            id="interactions-get"),
        pytest.param(
            "import litellm\ndef f(m):\n    return litellm.interactions.agents.list(model=m)",
            id="interactions-agents-list"),
        pytest.param(
            "import litellm\nasync def f(m):\n    return await litellm.vector_stores.alist(model=m)",
            id="vector-stores-list"),
        pytest.param(
            "import litellm.a2a_protocol as a2a\nasync def f(r):\n    return await a2a.asend_message(request=r)",
            id="a2a-not-importable-here"),
        pytest.param(
            "import litellm\ndef f(m):\n    return litellm.utils.valid_model(m)",
            id="utils-valid-model"),
        pytest.param(
            "import litellm\nasync def f(m):\n    return await getattr(litellm.anthropic.messages, 'acreate')(model=m)",
            id="getattr-on-a-submodule"),
        pytest.param(
            "import litellm\nasync def f(m):\n    return await litellm.some_future_api.acreate(model=m)",
            id="chain-litellm-cannot-resolve"),
    ])
    def test_a_submodule_route_with_no_key_is_seen(self, source: str) -> None:
        assert "litellm" in source, "the text filter skips it"
        assert len(_unkeyed_verb_calls(ast.parse(source))) == 1

    @pytest.mark.parametrize("source", [
        pytest.param(
            "import litellm\nasync def f(m, k):\n"
            "    return await litellm.anthropic.messages.acreate(model=m, api_key=k)",
            id="anthropic-alias-chain"),
        pytest.param(
            "from litellm.anthropic_interface.messages import acreate\nasync def f(m):\n"
            "    creds = await call_credentials(m)\n    return await acreate(model=m, **creds)",
            id="from-anthropic-messages-import-acreate"),
        pytest.param(
            "from litellm.anthropic_interface import messages\nasync def f(m, k):\n"
            "    return await messages.acreate(model=m, api_key=k)",
            id="from-anthropic-interface-import-messages"),
        pytest.param(
            "import litellm\nasync def f(m):\n"
            "    return await litellm.google_genai.agenerate_content(model=m, **(await call_credentials(m)))",
            id="google-genai-chain"),
        pytest.param(
            "import litellm.main as lm\nasync def f(m, k):\n    return await lm.acompletion(model=m, api_key=k)",
            id="import-litellm-main-as"),
        pytest.param(
            "import litellm.interactions as ix\nasync def f(m, i, k):\n"
            "    return await ix.aget(i, model=m, api_key=k)",
            id="interactions-get"),
        pytest.param(
            "import litellm.a2a_protocol as a2a\nasync def f(r, k):\n"
            "    return await a2a.asend_message(request=r, api_key=k)",
            id="a2a"),
        pytest.param(
            "import litellm\nasync def f(m, k):\n"
            "    return await getattr(litellm.anthropic.messages, 'acreate')(model=m, api_key=k)",
            id="getattr-on-a-submodule"),
    ])
    def test_a_keyed_submodule_route_passes(self, source: str) -> None:
        assert _unkeyed_verb_calls(ast.parse(source)) == []

    @pytest.mark.parametrize("source", [
        # `get` is a verb only on a litellm module. `model_cost` is a dict.
        pytest.param("import litellm\ndef f(m):\n    return litellm.model_cost.get(m)", id="dict-get"),
        pytest.param("import litellm\ndef f(c):\n    litellm.callbacks.append(c)", id="list-append"),
        pytest.param(
            "from litellm.types.utils import ModelResponse\ndef f():\n    return ModelResponse()",
            id="a-type"),
        pytest.param(
            "import litellm\ndef f(r):\n    return litellm.vector_stores.main.mock_vector_store_create_response(r)",
            id="a-named-non-verb"),
        pytest.param(
            "from litellm.caching.caching import Cache\ndef f():\n    return Cache()", id="the-cache"),
    ])
    def test_a_submodule_name_that_is_not_a_verb_passes(self, source: str) -> None:
        assert _unkeyed_verb_calls(ast.parse(source)) == []

    def test_every_litellm_entry_is_classified(self) -> None:
        """A new litellm module or package fails until a reviewer reads it."""
        entries = _litellm_entries()
        assert len(entries) > 40, f"the walk found {len(entries)} litellm entries, so it checks little"
        unclassified = sorted(entries - _REQUEST_API_ENTRIES - set(_NO_REQUEST_API))
        assert unclassified == [], (
            f"litellm entries in no set: {unclassified}. Read each one. Add one that "
            "a caller sends a model request through to _REQUEST_API_ENTRIES, and "
            "any other one to _NO_REQUEST_API with its reason."
        )
        assert not (_REQUEST_API_ENTRIES & set(_NO_REQUEST_API))
        stale = sorted((_REQUEST_API_ENTRIES | set(_NO_REQUEST_API)) - entries)
        assert stale == [], f"classified entries that litellm no longer has: {stale}"

    def test_every_function_on_a_request_api_face_is_classified(self) -> None:
        """The complete-class net of the submodules. A new face function fails."""
        faces = _faces()
        modules = [d for e in _REQUEST_API_ENTRIES for d in faces[e]]
        assert len(modules) > 40, f"the walk found {len(modules)} face modules, so it checks little"
        for must in ("litellm.anthropic_interface.messages", "litellm.google_genai.main",
                     "litellm.interactions.agents.main", "litellm.a2a_protocol.main"):
            assert must in modules, f"the walk lost {must}"
        unclassified = sorted({
            f"{dotted}.{name}"
            for e in _REQUEST_API_ENTRIES for dotted, fns in faces[e].items()
            for name in fns if name not in _ALL_VERBS and name not in _ALL_NOT_A_VERB
        })
        assert unclassified == [], (
            f"public functions on a litellm request API in no set: {unclassified}. "
            "Read each one. Add one that can send a provider key to "
            "_SUBMODULE_VERBS, and one that sends no request to "
            "_SUBMODULE_NOT_A_VERB, in its group."
        )

    def test_every_face_function_that_takes_a_key_is_classified(self) -> None:
        """The derivation rule on every walked face, request API or not.

        A helper module such as ``litellm.utils`` is not under the complete-class
        net. A function there that takes ``api_key``, or ``model`` and
        ``**kwargs``, still fails until a reviewer classifies it.
        """
        unclassified = sorted({
            f"{dotted}.{name}"
            for face in _faces().values() for dotted, fns in face.items()
            for name, keyed in fns.items()
            if keyed and name not in _ALL_VERBS and name not in _ALL_NOT_A_VERB
        })
        assert unclassified == [], (
            f"litellm functions that take a key in no set: {unclassified}. Read each "
            "one, and classify it in _SUBMODULE_VERBS or _SUBMODULE_NOT_A_VERB."
        )

    def test_each_submodule_name_is_a_real_litellm_function(self) -> None:
        """A misspelt name would guard nothing, and two sets never share a name."""
        import litellm

        seen = {name for face in _faces().values() for fns in face.values() for name in fns}
        missing = sorted(
            n for n in _SUBMODULE_VERBS | _SUBMODULE_NOT_A_VERB
            if n not in seen and not hasattr(litellm, n)
        )
        assert missing == [], f"names on no litellm face: {missing}"
        assert not (_SUBMODULE_VERBS & _ALL_NOT_A_VERB)
        assert not (_SUBMODULE_NOT_A_VERB & _LITELLM_VERBS)

    @pytest.mark.parametrize("verb", sorted(_SUBMODULE_VERBS))
    def test_each_submodule_verb_is_seen_through_each_route(self, verb: str) -> None:
        for source in (
            f"from litellm.vector_stores import {verb}\nasync def f(m):\n    return {verb}(model=m)",
            f"import litellm.interactions as ix\nasync def f(m):\n    return ix.{verb}(model=m)",
            f"import litellm\nasync def f(m):\n    return getattr(litellm.interactions, '{verb}')(model=m)",
        ):
            assert _unkeyed_verb_calls(ast.parse(source)) == [3], source


class TestAVerbPassedAsAValue:
    """Task 4569 (H-43d), P3: a verb passed to another call, to run later.

    The fence reads the keys of the call that takes the verb. A partial or a
    thread call that binds the key passes. ``asyncify(verb)`` does not, so
    pass ``partial(verb, **creds)`` to it instead.
    """

    @pytest.mark.parametrize("source", [
        pytest.param(
            "import litellm\nfrom litellm import asyncify\ndef f():\n    return asyncify(litellm.completion)",
            id="asyncify"),
        pytest.param(
            "import litellm\nfrom litellm import run_async_function\ndef f(m):\n"
            "    return run_async_function(litellm.acompletion, model=m)",
            id="run-async-function"),
        pytest.param(
            "import functools\nimport litellm\ndef f(m):\n"
            "    return functools.partial(litellm.acompletion, model=m)",
            id="partial"),
        pytest.param(
            "import asyncio\nfrom litellm import completion\nasync def f(m):\n"
            "    return await asyncio.to_thread(completion, model=m)",
            id="to-thread-of-a-from-import"),
        pytest.param(
            "import litellm\nasync def f(loop):\n    return await loop.run_in_executor(None, litellm.completion)",
            id="run-in-executor"),
        pytest.param(
            "import litellm\ndef f(run):\n    fn = litellm.aembedding\n    return run(fn)",
            id="a-bound-name"),
        pytest.param(
            "import litellm\ndef f(run, v):\n    return run(target=getattr(litellm, v))",
            id="getattr-as-a-keyword-value"),
        pytest.param(
            "import litellm\nfrom litellm import asyncify\ndef f():\n"
            "    return asyncify(litellm.anthropic.messages.create)",
            id="a-submodule-verb"),
        pytest.param(
            "from litellm import asyncify\ndef f():\n    return asyncify(acompletion)",
            id="a-bare-async-verb"),
    ])
    def test_a_verb_passed_with_no_key_is_seen(self, source: str) -> None:
        assert len(_unkeyed_verb_calls(ast.parse(source))) == 1

    @pytest.mark.parametrize("source", [
        pytest.param(
            "import functools\nimport litellm\ndef f(m, k):\n"
            "    return functools.partial(litellm.acompletion, model=m, api_key=k)",
            id="partial-keyed"),
        pytest.param(
            "import asyncio\nimport litellm\nasync def f(m):\n    creds = await call_credentials(m)\n"
            "    return await asyncio.to_thread(litellm.completion, model=m, **creds)",
            id="to-thread-keyed"),
        pytest.param(
            "import functools\nimport litellm\nfrom litellm import asyncify\ndef f(k):\n"
            "    return asyncify(functools.partial(litellm.completion, api_key=k))",
            id="asyncify-of-a-keyed-partial"),
        pytest.param(
            "import litellm\ndef f(r):\n    return isinstance(r, litellm.Router)", id="a-type-check"),
        pytest.param(
            "import litellm\ndef f(m):\n    return litellm.get_llm_provider(m)", id="a-non-verb-argument"),
        pytest.param(
            "import litellm\ndef f(log):\n    log(litellm.model_cost)", id="a-dict-argument"),
    ])
    def test_a_verb_passed_with_its_key_passes(self, source: str) -> None:
        assert _unkeyed_verb_calls(ast.parse(source)) == []
