"""``POST /chat/helper-completion`` and ``/chat/helper-stream``, as the member.

Task 6408. The web app has two helper routes: the follow-up suggestions
(``/api/chat/suggestions``) and the compaction of a long chat
(``/api/chat/sessions/[id]/compact``). Each one made its model call on the
gateway's ``/v1/chat/completions`` with the LLM bearer and NO member. A box
with the per-box deployment key refuses that call before any hop
(``console_resolve._require_proven_member_on_deployment``), because the member
chooses the organization that pays. So on Aroh the suggestions were always
empty, and each compaction failed.

This door is the fix. The web app calls it with ``gatewayHeaders`` when its
server flag ``CHAT_HELPER_VIA_GATEWAY`` is on. ``get_current_user`` (branch 1a)
binds the signed-in member as verified, and the one model call runs under
``job_member_scope`` of that member, as ``chat_summary_job._ask`` does. The
Router then signs the member, and the Console draws the org's credits.

**The rules.**

* The member and the org come from the session only (R5, R11). A body field
  that names an org or a member is ignored.
* ``kind`` is one of :data:`FEATURES`. It names the call for the usage report.
* ``model`` is used only when it is a tier in :data:`ALLOWED_MODELS`. Else the
  call uses :data:`DEFAULT_MODEL`.
* ``max_tokens`` is clamped to the cap of the kind (:data:`MAX_TOKENS`), and
  ``temperature`` to 0 to 1. Thinking is off, as the web routes asked.
* A 402 of the Router (no credits) answers 402. Each other fault answers 502
  with :data:`FAILED_DETAIL`. No answer echoes the model or an exception text.

**The streamed door** (PLN-6b, task 6800). ``POST /chat/helper-stream`` serves
the direct mode of the web chat, which made the same call with no member. The
web app calls it when a SECOND server flag, ``CHAT_DIRECT_VIA_GATEWAY``, is on.
The rules on the member, the org and the exception text bind it too. These
points differ:

* It takes no ``kind``. Its call is ``chat.direct``.
* The model may THINK, and the chat shows its thinking (:data:`STREAM_JOB`).
* The temperature is fixed (:data:`STREAM_TEMPERATURE`). A body that names one
  changes nothing.
* The answer size has its own cap (:data:`STREAM_MAX_TOKENS`). A smaller ask
  gets at least the floor of the job, so thinking leaves room for an answer.
* ``model`` is one of :data:`STREAM_MODELS`, after the picker's wire id becomes
  its tier name. Else the call uses :data:`STREAM_DEFAULT_MODEL`.
* Each piece of the answer leaves as one SSE frame when it comes, in the shape
  of OpenAI, and ``data: [DONE]`` ends a whole answer. The first piece decides
  the status, so a refusal before it keeps its own 4xx, with the code of
  ``run_errors``. A fault after it is one ``error`` frame and no ``[DONE]``.
* When the client leaves, the model call stops and the Router stream closes.

Fence: ``tests/unit/test_chat_helper_completion.py`` and
``tests/unit/test_chat_helper_stream.py``.
"""

from __future__ import annotations

import asyncio
import json
import math
from collections.abc import AsyncIterator
from typing import Any, Literal

from acb_auth import UserContext, get_current_user, require_feature_router
from acb_common import get_logger
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

_log = get_logger("gateway.chat_helper")

router = APIRouter(
    prefix="/chat", tags=["chat"],
    dependencies=[require_feature_router("chat")],
)

#: The feature name of each kind, for the usage report.
FEATURES: dict[str, str] = {
    "suggestions": "chat.suggestions",
    "compact": "chat.compact",
}

#: The largest answer of each kind. The web routes ask for these today.
MAX_TOKENS: dict[str, int] = {
    "suggestions": 150,
    "compact": 1_200,
}

#: The temperature of each kind when the body sends none.
DEFAULT_TEMPERATURE: dict[str, float] = {
    "suggestions": 0.7,
    "compact": 0.2,
}

#: The longest wait for the one model call of each kind, in seconds.
CALL_TIMEOUT_S: dict[str, float] = {
    "suggestions": 15.0,
    "compact": 90.0,
}

#: The tier of each call when the body names none, or names one off the list.
DEFAULT_MODEL = "tier-fast"

#: The tiers a body may name. A tier name only: the Router refuses a bare
#: model id with a 400 (``lib/helperModel.ts``).
ALLOWED_MODELS: frozenset[str] = frozenset({"tier-fast", "tier-balanced"})

#: The most messages in one call. The web routes send two.
MAX_MESSAGES = 8

#: The longest content of one message, in characters. The compact transcript
#: is the long one: each turn is at most 8,000 characters. The model call fits
#: the input to the window of the tier (``acompletion_with_fallback``).
MAX_CONTENT_CHARS = 500_000

#: The 502 detail. It is fixed, so no model or exception text reaches the web.
FAILED_DETAIL = {"code": "helper_failed", "message": "The AI helper did not answer."}

#: Thinking off, as the web routes asked (task 1128).
NO_THINKING: dict[str, str] = {"type": "disabled"}


# ── The streamed door ───────────────────────────────────────────────────────

#: The feature name of the direct mode, for the usage report.
STREAM_FEATURE = "chat.direct"

#: The tiers that the direct mode may name: the three of the chat picker.
STREAM_MODELS: frozenset[str] = frozenset({"tier-fast", "tier-balanced", "tier-powerful"})

#: The tier when the body names none, or one off the list. The direct mode of
#: the web app sends the wire id of this tier.
STREAM_DEFAULT_MODEL = "tier-balanced"

#: The largest answer. The Console holds the price of this many tokens while
#: the call runs, so a much larger cap could refuse an organization that can pay.
STREAM_MAX_TOKENS = 16_000

#: The kind of work (``acb_llm.jobs``). The model may think, and the chat shows
#: its thinking. So a body that asks for a very small answer gets the floor of
#: this job, because the thinking and the answer share the cap.
STREAM_JOB = "judgement"

STREAM_TEMPERATURE = 0.2

#: The most messages, and the most characters of all of them. The model call
#: fits the input to the window of the tier, so these only bound the request.
STREAM_MAX_MESSAGES = 1_000
STREAM_MAX_CHARS = 2_000_000

#: The longest wait for the first piece, for the next piece, and for the whole
#: answer, in seconds. The web route stops at 310 s.
STREAM_FIRST_PIECE_S = 90.0
STREAM_NEXT_PIECE_S = 60.0
STREAM_WHOLE_S = 300.0

#: How often the door asks if the client left, before the first piece.
STREAM_LEFT_CHECK_S = 1.0

#: The pieces that wait for a slow client. Then the model call waits too.
STREAM_QUEUE = 64

#: The words of a refusal that is not about credits. They never quote the Router.
REFUSED_MESSAGE = "The AI refused this request."


class HelperMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    role: Literal["system", "user", "assistant"]
    content: str = Field(max_length=MAX_CONTENT_CHARS)


class HelperCompletionBody(BaseModel):
    """The body. ``extra="ignore"``: an org or member field has no effect."""

    model_config = ConfigDict(extra="ignore")

    kind: Literal["suggestions", "compact"]
    messages: list[HelperMessage] = Field(min_length=1, max_length=MAX_MESSAGES)
    model: str | None = None
    max_tokens: int | None = None
    temperature: float | None = None


class HelperStreamBody(BaseModel):
    """The body of the streamed door. An org or member field has no effect."""

    model_config = ConfigDict(extra="ignore")

    messages: list[HelperMessage] = Field(min_length=1, max_length=STREAM_MAX_MESSAGES)
    model: str | None = None
    max_tokens: int | None = None

    @field_validator("messages")
    @classmethod
    def _bounded(cls, value: list[HelperMessage]) -> list[HelperMessage]:
        if sum(len(m.content) for m in value) > STREAM_MAX_CHARS:
            raise ValueError(f"the messages hold more than {STREAM_MAX_CHARS} characters")
        return value


def clamp_tokens(kind: str, asked: int | None) -> int:
    """The answer size: the cap of *kind*, or less when the body asks for less."""
    return _at_most(MAX_TOKENS[kind], asked)


def _at_most(cap: int, asked: int | None) -> int:
    if asked is None or asked < 1:
        return cap
    return min(asked, cap)


def clamp_temperature(kind: str, asked: float | None) -> float:
    """A temperature from 0 to 1. A missing or non-finite value is the default."""
    if asked is None or not math.isfinite(asked):
        return DEFAULT_TEMPERATURE[kind]
    return min(1.0, max(0.0, float(asked)))


def pick_model(asked: str | None) -> str:
    """The tier of the call: the asked tier when the list holds it."""
    name = (asked or "").strip()
    return name if name in ALLOWED_MODELS else DEFAULT_MODEL


def pick_stream_model(asked: str | None) -> str:
    """The tier of a streamed call. A wire id of the picker becomes its tier."""
    from acb_llm.routed import router_tier

    name = router_tier((asked or "").strip())
    return name if name in STREAM_MODELS else STREAM_DEFAULT_MODEL


def _member_of(user: UserContext) -> str:
    """The signed-in member of the session, or a 401."""
    member = (user.email or "").strip()
    if "@" not in member:
        # The router gate answers 401 first. This line keeps a call with no
        # member from reaching the model if the gate ever changes.
        raise HTTPException(status_code=401, detail="Authentication required")
    return member


@router.post("/helper-completion")
async def helper_completion(
    body: HelperCompletionBody,
    user: UserContext = Depends(get_current_user),
) -> dict[str, str]:
    """One model call for a chat helper, as the signed-in member."""
    member = _member_of(user)

    from acb_common._log import job_member_scope
    from acb_llm import context
    from acb_llm.routed import OUT_OF_CREDITS, RoutedRefusal

    kind = body.kind
    messages = [{"role": m.role, "content": m.content} for m in body.messages]
    try:
        with job_member_scope(member, app="chat"):
            async with asyncio.timeout(CALL_TIMEOUT_S[kind]):
                resp, _used = await context.acompletion_with_fallback(
                    model=pick_model(body.model),
                    messages=messages,
                    max_tokens=clamp_tokens(kind, body.max_tokens),
                    temperature=clamp_temperature(kind, body.temperature),
                    source="chat",
                    feature=FEATURES[kind],
                    thinking=dict(NO_THINKING),
                )
        content = resp.choices[0].message.content
    except RoutedRefusal as exc:
        if exc.status == 402:
            _log.warning("chat.helper_no_credits", kind=kind)
            raise HTTPException(
                status_code=402,
                detail={"code": "no_credits", "message": OUT_OF_CREDITS},
            ) from None
        _log.warning("chat.helper_refused", kind=kind, router_status=exc.status)
        raise HTTPException(status_code=502, detail=FAILED_DETAIL) from None
    except Exception as exc:  # each fault is one fixed 502
        # The type only. The text can hold the vendor's words or the prompt.
        _log.warning("chat.helper_failed", kind=kind, error_type=type(exc).__name__)
        raise HTTPException(status_code=502, detail=FAILED_DETAIL) from None
    return {"content": content if isinstance(content, str) else ""}


#: The model calls that run now. The event loop holds a task weakly, so a call
#: whose client left needs this until it has closed its stream.
_CALLS: set[asyncio.Task[None]] = set()


class _MemberStream(StreamingResponse):
    """A stream that stops its model call on every exit.

    ⚠️ ``StreamingResponse`` never closes its body. A client that leaves while a
    frame is on its way, or before the body starts, leaves the body suspended,
    and its ``finally`` then runs late or not at all. So the response itself
    cancels the call, and the cancel closes the Router stream.
    """

    def __init__(self, body: AsyncIterator[str], call: asyncio.Task[None]) -> None:
        super().__init__(
            body, media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
        self._call = call

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._call.cancel()


def _frame(delta: dict[str, str]) -> str:
    """One piece of the answer, as a chunk of the OpenAI chat stream."""
    return "data: " + json.dumps({"choices": [{"index": 0, "delta": delta}]}) + "\n\n"


def _refused(exc: Exception) -> HTTPException:
    """The answer to a call that failed before its first piece.

    A refusal of the Router keeps its status and gets the code that the chat
    card reads. The text is ours, because the Router can quote a vendor.
    """
    from acb_llm.context import StreamTimeout
    from acb_llm.routed import OUT_OF_CREDITS, RoutedRefusal
    from acb_llm.run_errors import refusal_code

    if isinstance(exc, RoutedRefusal) and 400 <= exc.status < 500:
        _log.warning("chat.stream_refused", router_status=exc.status)
        return HTTPException(status_code=exc.status, detail={
            "code": refusal_code(exc.status, exc.body),
            "message": OUT_OF_CREDITS if exc.status == 402 else REFUSED_MESSAGE,
        })
    _log.warning("chat.stream_failed", error_type=type(exc).__name__)
    if isinstance(exc, StreamTimeout):
        return HTTPException(status_code=504, detail={**FAILED_DETAIL, "code": "timeout"})
    return HTTPException(status_code=502, detail={**FAILED_DETAIL, "code": "ai_unavailable"})


@router.post("/helper-stream")
async def helper_stream(
    body: HelperStreamBody,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> StreamingResponse:
    """One streamed model call for the direct chat mode, as the signed-in member."""
    member = _member_of(user)

    from acb_common._log import job_member_scope

    pieces: asyncio.Queue[tuple[str, Any]] = asyncio.Queue(maxsize=STREAM_QUEUE)
    with job_member_scope(member, app="chat"):
        # The task copies the context here, so the member stays with the call.
        call = asyncio.create_task(_answer(body, pieces))
    _CALLS.add(call)
    call.add_done_callback(_CALLS.discard)
    try:
        first = await _first_piece(pieces, request)
    except BaseException:
        call.cancel()
        raise
    if first is None:
        call.cancel()
        _log.info("chat.stream_client_left", before_first_piece=True)
        # Nobody reads it. 499 is what a proxy logs for a client that left.
        raise HTTPException(status_code=499, detail="The client left.")
    kind, value = first
    if kind == "failed":
        raise _refused(value) from None
    return _MemberStream(_sse(first, pieces), call)


async def _answer(body: HelperStreamBody, pieces: asyncio.Queue[tuple[str, Any]]) -> None:
    """Run the model call, and put each piece of it in *pieces* as it comes.

    ``acompletion_stream_text`` is the one streaming seam: the Router with the
    member of the run, or the direct arm of a dev box. Its close is the close
    of the Router stream, also when this task is cancelled.
    """
    from acb_llm import context

    async def on_delta(kind: str, text: str) -> None:
        await pieces.put((kind, text))

    try:
        await context.acompletion_stream_text(
            model=pick_stream_model(body.model),
            messages=[{"role": m.role, "content": m.content} for m in body.messages],
            max_tokens=_at_most(STREAM_MAX_TOKENS, body.max_tokens),
            temperature=STREAM_TEMPERATURE,
            on_delta=on_delta,
            source="chat",
            feature=STREAM_FEATURE,
            job=STREAM_JOB,
            first_chunk_s=STREAM_FIRST_PIECE_S,
            idle_s=STREAM_NEXT_PIECE_S,
            total_s=STREAM_WHOLE_S,
        )
    except Exception as exc:  # the reader decides what each fault becomes
        await pieces.put(("failed", exc))
    else:
        await pieces.put(("done", None))


async def _first_piece(
    pieces: asyncio.Queue[tuple[str, Any]], request: Request,
) -> tuple[str, Any] | None:
    """The first piece, or ``None`` when the client left before it came."""
    while True:
        try:
            return await asyncio.wait_for(pieces.get(), timeout=STREAM_LEFT_CHECK_S)
        except TimeoutError:
            if await request.is_disconnected():
                return None


async def _sse(
    first: tuple[str, Any], pieces: asyncio.Queue[tuple[str, Any]],
) -> AsyncIterator[str]:
    """The frames of the answer. Each piece leaves before the next one is read."""
    kind, value = first
    while kind in ("reasoning", "content"):
        yield _frame({"reasoning_content" if kind == "reasoning" else "content": value})
        kind, value = await pieces.get()
    if kind == "done":
        yield "data: [DONE]\n\n"
        return
    # The status line is gone, so the fault is a frame. With no `[DONE]`, a
    # part answer never reads as a whole one.
    yield "data: " + json.dumps({"error": _refused(value).detail}) + "\n\n"
