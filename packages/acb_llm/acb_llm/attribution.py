"""Stamp WHO and WHICH APP on every model call an agent makes. Usage slice 1.

Spec: ``ai_metering_and_analytics.md`` §5 · D66 · H-73 (the member proof).

🔴 **The Router has always read these headers, and nobody ever sent them.**
Measured on production, 2026-09-24, on the first real Projects chat after the
Router went live: five calls, each with ``agent`` filled in and ``member``,
``app`` and ``run`` all empty. The gateway reads ``X-CC-Member``,
``X-CC-Member-Proof``, ``X-CC-Module`` and ``X-CC-Run``, and forwards them to
the Console. The agents send only ``X-CC-Agent``, as a fixed header chosen
when the client is built.

A fixed header cannot carry the member, because one client serves every person
who chats with that agent. So the stamp happens PER REQUEST, from the run
context the executor bound for the run making the call. ``httpx`` runs a
request hook on the task that sends the request, so the hook sees exactly that
run's fields.

## One seam, five callers

The four app agents and the orchestrator each built their own
``OpenAIChatCompletionClient``. They now build it on
:func:`attributed_openai`, so a sixth agent cannot forget the member — it gets
the stamp by using the same constructor as its neighbours.

## What is signed, and what is only claimed

``X-CC-Member`` names the member for every report. ``X-CC-Member-Proof`` is
added only when the executor marked the member VERIFIED, which means the route
took it from the signed-in session. A cap may key on a proven member alone
(H-73), so the proof must never be minted for a name a request body chose.
"""
from __future__ import annotations

import contextlib
import hashlib
from collections.abc import Iterator
from contextvars import ContextVar
from decimal import ROUND_DOWN, Decimal
from typing import Any

import httpx

__all__ = [
    "BUILD",
    "attributed_copilot_provider",
    "attributed_openai",
    "attributed_openai_sync",
    "attribution_headers",
    "build_key",
    "build_scope",
    "current_build",
    "in_run_ceiling",
    "run_ceiling_scope",
    "run_ceiling_text",
]

#: The headers the gateway's ``/v1`` reads. Named once, so the gateway and this
#: module cannot spell one of them two ways. ``X-CC-Source`` was the second
#: spelling of the app, and the gateway never read it.
MEMBER = "X-CC-Member"
MODULE = "X-CC-Module"
RUN = "X-CC-Run"
AGENT = "X-CC-Agent"
#: The ceiling of one run, in credits (AUTO-8b-2b). It can only LOWER the
#: Router's fixed tripwire. The Console parses it and takes the min.
RUN_CEILING = "X-CC-Run-Ceiling"
#: The key of one Studio build (STU-J3b-2a, ``ai_studio_rows/J3b.md``). The
#: Console sums the spend of the build and stops it at its cap.
#: ``acb_auth.console_resolve.BUILD_HEADER`` spells the same name, and
#: ``tests/unit/test_build_key_header.py`` pins the two.
BUILD = "X-CC-Build"

#: The places of a ceiling on the wire. The Console refuses a fifth place.
_CEILING_PLACES = Decimal("0.0001")

#: The ceiling text that :func:`run_ceiling_scope` bound on this task, or None.
#: ⚠️ A ContextVar, not a run-context key. So it never reaches a log line, no
#: request can set it, and a task or ``asyncio.to_thread`` inherits it.
_RUN_CEILING: ContextVar[str | None] = ContextVar("acb_run_ceiling", default=None)

#: The build key that :func:`build_scope` bound on this task, or None. The
#: same shape as ``_RUN_CEILING``, for the same reasons: no request can set
#: it, and it reaches no log line.
_BUILD: ContextVar[str | None] = ContextVar("acb_build_key", default=None)


def run_ceiling_text(credits: Decimal) -> str:
    """*credits* as the wire text of ``X-CC-Run-Ceiling``: 4 places, never more.

    ⚠️ It rounds DOWN, because a lower ceiling is the safe side. A value
    below 0 gives ``"0.0000"``, so the Router refuses each call of the run.
    A value that is not a finite ``Decimal`` raises ``ValueError``.
    """
    if isinstance(credits, bool) or not isinstance(credits, Decimal | int):
        raise ValueError("a run ceiling is a Decimal of credits")
    amount = Decimal(credits)
    if not amount.is_finite():
        raise ValueError("a run ceiling must be finite")
    amount = max(amount, Decimal(0))
    return str(amount.quantize(_CEILING_PLACES, rounding=ROUND_DOWN))


@contextlib.contextmanager
def run_ceiling_scope(credits: Decimal) -> Iterator[str]:
    """Send ``X-CC-Run-Ceiling: <credits>`` on each model call in this block.

    The headless turn (AUTO-8b-2b) binds the credits that its goal has left,
    at the start of each round. A skill test (TOF-3b F4b,
    ``gateway.studio.skill_tests.run_suite``) binds the credits that its cap
    has left, for each test. A chat call binds nothing, so it sends no header.

    🔴 The header can only LOWER the Router's ceiling of the run, never raise
    it. The Console holds that rule (``customer_console.credits.run_ceiling_for``).
    This module only formats the value, and the gateway only forwards it.

    Scoped: the value before the block comes back on exit.
    """
    text = run_ceiling_text(credits)
    held = _RUN_CEILING.get()
    token = _RUN_CEILING.set(text)
    try:
        yield text
    finally:
        try:
            _RUN_CEILING.reset(token)
        except ValueError:  # a token from another context
            _RUN_CEILING.set(held)


def in_run_ceiling() -> bool:
    """True inside :func:`run_ceiling_scope`: a round of the headless turn,
    the one caller. A chat call is never inside it. A tool reads this to
    keep within the time cap of the round (CRM-Q25e: no long CRM read)."""
    return _RUN_CEILING.get() is not None


def build_key(thread_id: str | None) -> str | None:
    """The build key of the chat session *thread_id*, or None (STU-J3b-2a).

    The key is ``b-`` and the first 32 hex characters of
    ``sha256(<tenant org id> + "\\x1f" + <thread id>)``. The org id is the
    BOUND tenant of the run (``acb_common.db.current_tenant``), never an
    argument, so a caller cannot choose the org (R5). The key never names
    the session, and two orgs never share a key.

    None with no bound tenant or no thread id. Then no build key travels,
    and the run ceiling still covers the call.
    """
    thread = str(thread_id or "").strip()
    if not thread:
        return None
    try:
        from acb_common.db import current_tenant

        org = str(current_tenant() or "").strip()
    except Exception:
        return None
    if not org:
        return None
    digest = hashlib.sha256(f"{org}\x1f{thread}".encode()).hexdigest()
    return f"b-{digest[:32]}"


@contextlib.contextmanager
def build_scope(key: str | None) -> Iterator[str | None]:
    """Send ``X-CC-Build: <key>`` on each model call in this block.

    The executor's stream path is the one caller. It opens the scope only for
    a turn of the ``studio`` pack, for a member that Studio admits
    (``ai_studio_rows/J3b.md`` decision 4). Fence:
    ``tests/unit/test_build_key_header.py::test_only_the_executor_binds_the_build_scope``.

    A *key* of None binds nothing, so the block sends no header. Scoped: the
    value before the block comes back on exit.
    """
    held = _BUILD.get()
    token = _BUILD.set(key)
    try:
        yield key
    finally:
        try:
            _BUILD.reset(token)
        except ValueError:  # a token from another context
            _BUILD.set(held)


def current_build() -> str | None:
    """The build key that :func:`build_scope` bound on this task, or None."""
    return _BUILD.get()


def _proof_for(member: str) -> str | None:
    """A signed proof for ``member``, or ``None`` when this box cannot sign.

    ⚠️ Imported lazily, as ``routed.py`` does. An agent script that never makes
    a routed call has no reason to load the auth package.
    """
    try:
        from acb_auth import member_proof
        from acb_common.settings import get_settings

        secret = str(getattr(get_settings(), "gateway_session_secret", "") or "")
        if secret.strip() in member_proof.PUBLIC_DEFAULT_SECRETS or not secret.strip():
            return None
        return member_proof.sign_member(member, secret)
    except Exception:
        return None


def attribution_headers(ctx: dict[str, str] | None = None) -> dict[str, str]:
    """The ``X-CC-*`` headers for the run bound on this task.

    Pass ``ctx`` to test a context directly. Leave it ``None`` in production,
    and the current run context is read.

    ⚠️ **An absent field is OMITTED, never sent empty.** The Console records an
    empty string as a member, which reads as an attribution somebody made
    rather than as the absence of one.

    ⚠️ **A member without an ``@`` is not a member.** An automation binds names
    like ``anonymous`` or a service id, and billing those as a person would
    put every automation's spend under one fake name on the usage page.
    """
    if ctx is None:
        try:
            from acb_common import get_run_context

            ctx = get_run_context()
        except Exception:
            ctx = {}

    out: dict[str, str] = {}
    member = str(ctx.get("user") or "").strip()
    if "@" in member:
        out[MEMBER] = member
        if ctx.get("member_verified") == "1":
            proof = _proof_for(member)
            if proof:
                from acb_auth.member_proof import MEMBER_PROOF_HEADER

                out[MEMBER_PROOF_HEADER] = proof
    app = str(ctx.get("app") or "").strip()
    if app:
        out[MODULE] = app
    run_id = str(ctx.get("run_id") or "").strip()
    if run_id:
        out[RUN] = run_id
    # The ONE agent rule, shared with `routed.run_attribution`: the bound
    # agent, else `<app>.automation`, and a chat agent never passes as an
    # automation name (AI-call attribution, 2026-10-10).
    from acb_common._log import attributed_agent

    agent = attributed_agent(ctx, app) or ""
    if agent:
        out[AGENT] = agent
    # AUTO-8b-2b. Only :func:`run_ceiling_scope` sets it. It does not wait for
    # a run id: a ceiling with no run reaches the Console, which answers 400.
    # Dropping it here would serve the call with no ceiling at all.
    ceiling = _RUN_CEILING.get()
    if ceiling is not None:
        out[RUN_CEILING] = ceiling
    # STU-J3b-2a. Only :func:`build_scope` sets it, from a key that the
    # executor derived on the server.
    build = _BUILD.get()
    if build:
        out[BUILD] = build
    return out


def attributed_copilot_provider(provider: dict[str, Any] | None) -> dict[str, Any] | None:
    """A COPY of a Copilot SDK ``provider`` dict that carries this run's headers.

    The Copilot SDK path has no ``httpx`` client of ours to hook. Its CLI makes
    the model call, and it sends the ``headers`` of the session's
    ``ProviderConfig`` (SDK 1.0 and later, H-181). So the stamp happens when
    the session is created or resumed, inside the run that uses it.

    ⚠️ **Call it at session time, never when the agent is built.** One agent
    object serves every run, so a provider stamped at build time names the
    first person forever. That is a wrong bill, which is worse than a blank.

    ⚠️ **It returns a copy.** The agent's ``_default_options["provider"]`` is
    shared by every run of that agent. Writing into it would race.

    ⚠️ **The run context wins over a stale stamp.** Any ``X-CC-*`` header the
    input already carries is dropped first, so a provider that was stamped
    for one run cannot leak its member into the next run.
    """
    if not provider:
        return provider
    kept = {
        k: v for k, v in dict(provider.get("headers") or {}).items()
        if not str(k).lower().startswith("x-cc-")
    }
    return {**provider, "headers": {**kept, **attribution_headers()}}


def _stamp_now(request: httpx.Request) -> None:
    """The request hook of the sync client. Adds what is missing and never overwrites.

    ⚠️ **Never overwrites**, because a caller that set a header on purpose knows
    something the run context does not. The agents set ``X-CC-Agent`` to their
    own name, and a delegated sub-agent's run context may still carry its
    parent's.

    ⚠️ **Swallows its own failures.** Attribution that cannot be computed is a
    blank column on a report. Raising here would fail the model call itself.
    """
    try:
        for name, value in attribution_headers().items():
            if name not in request.headers:
                request.headers[name] = value
    except Exception:
        pass


async def _stamp(request: httpx.Request) -> None:
    """The request hook of the async client. :func:`_stamp_now` is the rule."""
    _stamp_now(request)


async def _learn_served(response: httpx.Response) -> None:
    """The response hook. Task 6391: keep the family of the served model.

    It only reads the headers of a LiteLLM proxy answer
    (``acb_llm.served_family``). It changes no request and no answer, and it
    swallows its own failures.
    """
    try:
        from acb_llm.served_family import learn_from_headers

        learn_from_headers(response.headers)
    except Exception:
        pass


def attributed_openai(
    *,
    base_url: str,
    api_key: str,
    default_headers: dict[str, str] | None = None,
) -> Any:
    """An ``AsyncOpenAI`` whose every request carries this run's attribution.

    Hand it to ``OpenAIChatCompletionClient(async_client=...)``.

    ⚠️ **``DefaultAsyncHttpxClient``, not a bare ``httpx.AsyncClient``.** The
    OpenAI SDK sets its own timeout and connection limits on the client it
    builds for itself. A bare client would silently replace them with
    httpx's defaults, which time out a long completion after five seconds.

    ⚠️ **The transport rides through a Router restart** (owner report,
    2026-10-08). :class:`acb_llm.ride_through.RideThroughTransport` retries a
    REFUSED connection only, and that module says why nothing can run twice.

    ⚠️ **It WRAPS the client's own transport, after the client is built.**
    Passing ``transport=`` instead would make httpx drop the SDK's connection
    limits and its proxy settings, and it would collide with every test that
    hands the factory a mock transport. ``_transport`` is private to httpx,
    so ``test_router_ride_through.py`` asserts the wrap is in place: a
    renamed attribute fails that test instead of silently losing the retry.

    🔴 **A fixed ``X-CC-Agent`` goes through ``acb_common.chat_agent_label``**
    (AI-call attribution, 2026-10-10). Every MAF client sets its agent name
    here, and :func:`_stamp` never overwrites it. A MAF manifest slug may hold
    a dot, so a member agent with the slug ``email.rule_match`` wrote that
    name into the platform's own usage rows. Doing it HERE, once, covers each
    agent that builds its client on this seam, including a new one.
    """
    import openai
    from acb_common._log import chat_agent_label

    from acb_llm.budget_stop import BudgetStopTransport
    from acb_llm.ride_through import RideThroughTransport

    headers = dict(default_headers) if default_headers is not None else None
    if headers and headers.get(AGENT):
        headers[AGENT] = chat_agent_label(headers[AGENT])
    http_client = openai.DefaultAsyncHttpxClient(
        event_hooks={"request": [_stamp], "response": [_learn_served]},
    )
    # Task 6368: after a budget refusal, each send of the turn gets the same
    # refusal here, and no byte leaves the process. It sits inside the
    # ride-through, because a local refusal is an answer and is passed on.
    http_client._transport = RideThroughTransport(
        BudgetStopTransport(http_client._transport),
    )
    return openai.AsyncOpenAI(
        base_url=base_url,
        api_key=api_key,
        default_headers=headers,
        http_client=http_client,
    )


def attributed_openai_sync(*, base_url: str, api_key: str) -> Any:
    """The sync twin of :func:`attributed_openai`, for a library with sync code.

    Mem0 is the one caller (PLN-6c, task 6801). Its chat model holds a sync
    ``OpenAI`` client, and one Mem0 client serves the whole process. So the
    member is never on the client. The hook reads the run context for EACH
    request, as the async client does, on the thread that sends it.

    ⚠️ **The thread must hold the run context.** ``asyncio.to_thread`` copies
    it, and ``MemoryClient`` uses only that. A bare ``Thread`` or a
    ``ThreadPoolExecutor`` does not copy it, and then the call names nobody.

    ⚠️ **It has no ride-through and no budget stop.** Both are async transports
    for an agent turn. A memory call is a background call, and a refusal ends it.

    Fence: ``tests/unit/test_memory_calls_send_proof.py``.
    """
    import openai

    return openai.OpenAI(
        base_url=base_url,
        api_key=api_key,
        http_client=openai.DefaultHttpxClient(event_hooks={"request": [_stamp_now]}),
    )
