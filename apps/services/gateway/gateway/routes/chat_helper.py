"""``POST /chat/helper-completion`` — the two small chat helpers, as the member.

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

Fence: ``tests/unit/test_chat_helper_completion.py``.
"""

from __future__ import annotations

import asyncio
import math
from typing import Literal

from acb_auth import UserContext, get_current_user, require_feature_router
from acb_common import get_logger
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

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


def clamp_tokens(kind: str, asked: int | None) -> int:
    """The answer size: the cap of *kind*, or less when the body asks for less."""
    cap = MAX_TOKENS[kind]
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


@router.post("/helper-completion")
async def helper_completion(
    body: HelperCompletionBody,
    user: UserContext = Depends(get_current_user),
) -> dict[str, str]:
    """One model call for a chat helper, as the signed-in member."""
    member = (user.email or "").strip()
    if "@" not in member:
        # The router gate answers 401 first. This line keeps a call with no
        # member from reaching the model if the gate ever changes.
        raise HTTPException(status_code=401, detail="Authentication required")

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
