"""Name a failed agent run with one stable CODE, for the member's chat.

Owner report, 2026-10-08. A Projects chat showed the member this, word for
word, in a red box::

    ("<class 'agent_framework_openai._chat_completion_client.
    OpenAIChatCompletionClient'> service failed to complete the prompt:
    Connection error.", APIConnectionError('Connection error.'))

Then it told them to run ``sudo journalctl -u acb-gateway`` on a server they
cannot reach. The cause was a gateway restart: the agent's model call goes to
our own Router on the same box, and nothing listened for about ten seconds.

## The rule

The server knows what failed, because it holds the exception. The browser holds
only a string. So the server names the failure, and the browser maps the name
to words. **The browser never parses a Python repr.**

:data:`RUN_ERROR_CODES` is the whole vocabulary. ``src/lib/runErrors.ts`` in
the control plane holds the words for each code, and
``tests/unit/test_run_errors.py`` fails when the two lists disagree.

## What a RUN_ERROR carries

:func:`run_error_event` builds the AG-UI ``RUN_ERROR`` frame. ``code`` is one
of the codes. ``ref`` is a short id that the same function writes to the log,
so an operator can find the full failure from what the member reads out.
``message`` keeps the raw text, and the chat shows it only inside a fold.
``error_type`` keeps the class name for logs and tests. The chat route drops
it.

⚠️ AG-UI's ``code`` field carried a Python class name before this module
(``type(exc).__name__``). Nothing read it. It now carries a code from the
vocabulary, which is what the field is for.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import re
import uuid
from typing import Any

from acb_common import get_logger

__all__ = [
    "BUDGET_CODES",
    "OUT_OF_CREDITS",
    "RUN_ERROR_CODES",
    "budget_code",
    "classify_run_error",
    "classify_status",
    "credits_refused",
    "known_refusal",
    "refusal_code",
    "run_error_event",
    "run_ref",
]

#: The ONE sentence for a member when the Router answers 402 (no credits).
#: The WhatsApp bot (``bot_run.REPLY_CREDITS``) and ``analyze_image``
#: (WS-VOX VOX-3) send it as it is. Fence: ``tests/unit/test_wac_bot_run.py``.
OUT_OF_CREDITS = (
    "Your organization is out of AI credits. An admin can add credits in "
    "Settings, Billing."
)

_log = get_logger("acb_llm.run_errors")

#: Every code a RUN_ERROR may carry. Append only. A renamed code shows the
#: member the ``unknown`` words until the browser learns the new name.
RUN_ERROR_CODES: tuple[str, ...] = (
    "connection",
    "timeout",
    "rate_limited",
    "credits",
    "model_refused",
    "permission",
    "cancelled",
    "run_in_progress",
    "unknown",
    # The browser's own: the chat route's session ended (a 401 from the
    # gateway to the route). The server never sends it, because a 401 here
    # is our own key to our own Router.
    "signed_out",
    # A restart (incident 2026-10-09). `updating` is the browser's own: the
    # gateway did not answer, so the chat holds the message and sends it when
    # the gateway is back. `interrupted` is a run a restart ended, whose saved
    # reply carries the `run_interrupted` marker. `run_restarted` is a card
    # answer that reached a dead run (`POST /agent/respond-input`).
    "updating",
    "interrupted",
    "run_restarted",
    # The browser's own (review of #942): that answer met a live run, so it
    # steered that run (#920), and the server folded it into the reply.
    "run_restarted_steered",
    # WS-51 S2, the browser's own: a card answer from a tab whose account is
    # no longer the signed-in one. The route refuses it before the gateway,
    # so the answer never reaches the other account's org.
    "answer_in_other_account",
    # WS-51 D-3: the member already has CHAT_MAX_RUNS_PER_MEMBER live runs.
    # `/agent/run/stream` refuses with 429 `too_many_runs` before the run
    # starts, and the chat route names the code from that body. The chat
    # keeps the member's words and never retries by itself.
    "too_many_runs",
    # AO-3 (incident 2026-11-17): the AI Router could not answer. Every step
    # of its chain refused, the Router was down, or it answered a 502 or a
    # 503. The chat draws the resting card with "Try again". A transport
    # failure (nothing listened) stays `connection`.
    "ai_unavailable",
    # HRD-16, the browser's own: a card answer that a run already took, from
    # another device or a double tap. `POST /agent/respond-input` refuses the
    # repeat with 409 `answered_once`, and the chat sends nothing again.
    "answered_once",
    # Task 4036, the browser's own: the same 409 with `by_you` true. The run
    # already took THIS member's answer, so the words stay out of the composer.
    "answered_by_you",
    # STU-J3b-2b: a 403 whose reason is `build_cap_exceeded` (the Studio build
    # used its credits). `run_ceiling_exceeded` is `answer_cap`.
    "credit_cap",
    # Task 4731 (WB-45), the browser's own: a 409 whose body names
    # `forwarded_thread`. The thread holds a message that was forwarded on
    # WhatsApp, so the gateway refuses each web run in it, and the card
    # offers no Retry. Each other 409 stays `run_in_progress`.
    "forwarded_thread",
    # RUN-CEIL-1 (task 4718): a 403 whose reason is `run_ceiling_exceeded`. One
    # answer used the credits that one answer may use. The work so far is
    # saved, and the chat offers Continue.
    "answer_cap",
    # Task 6818: three 403s of the Router's member door, each named by the fixed
    # text of its body (`_REFUSAL_TEXTS`). The member holds no seat of the app,
    # the organization is closed for AI, or the Router found no organization.
    "no_seat",
    "org_suspended",
    "no_org",
)

#: The longest raw text a RUN_ERROR keeps. It is shown inside the fold only.
_MESSAGE_CHARS = 2000

#: How deep the exception walk goes. A loop in a chain must not hang an error
#: path, and twenty links is far past any real wrapper stack.
_CHAIN_LIMIT = 20


def classify_status(status: int) -> str:
    """The code for an HTTP status from the Router or the model.

    ⚠️ **A 401 is ``unknown``, not ``permission``.** It means our own key to
    our own Router is wrong. The member cannot fix that, and "ask an admin"
    would send them to a person who cannot fix it either.

    ⚠️ **A 502 or a 503 is ``ai_unavailable`` (AO-3).** A model call goes to
    our own Router door, and that door answers 502 when the Router produced
    no answer: every step of the chain refused, or the Router was down. A
    refused connection, where nothing listened, is ``connection``, because
    it carries no status.
    """
    if status == 402:
        return "credits"
    if status == 403:
        return "permission"
    if status == 429:
        return "rate_limited"
    if status == 409:
        # `_refuse_if_another_run_is_active`: another member's run holds the
        # thread.
        return "run_in_progress"
    if status in (408, 504):
        return "timeout"
    if status in (400, 404, 413, 422):
        return "model_refused"
    if status in (502, 503):
        return "ai_unavailable"
    return "unknown"


def _chain(exc: BaseException) -> list[BaseException]:
    """*exc* and everything it wraps, outermost first, each once.

    Four links, because the agent framework uses all of them.
    ``inner_exception`` and ``args`` carry the SDK error inside a
    ``ChatClientException`` (``super().__init__(message, inner_exception)``,
    which is why the member saw a tuple). ``__cause__`` is ``raise … from``,
    and ``__context__`` is an exception raised while another was handled.
    """
    out: list[BaseException] = []
    seen: set[int] = set()
    queue: list[BaseException | None] = [exc]
    while queue and len(out) < _CHAIN_LIMIT:
        cur = queue.pop(0)
        if cur is None or id(cur) in seen:
            continue
        seen.add(id(cur))
        out.append(cur)
        inner = getattr(cur, "inner_exception", None)
        queue.append(inner if isinstance(inner, BaseException) else None)
        queue.append(cur.__cause__)
        queue.append(cur.__context__)
        queue.extend(a for a in getattr(cur, "args", ()) if isinstance(a, BaseException))
    return out


def _status_of(exc: BaseException) -> int | None:
    """The HTTP status an exception carries, or None.

    ``openai.APIStatusError`` and FastAPI's ``HTTPException`` carry
    ``status_code``. ``httpx.HTTPStatusError`` carries it on ``response``.
    """
    status = getattr(exc, "status_code", None)
    if isinstance(status, int) and 100 <= status <= 599:
        return status
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None)
    if isinstance(status, int) and 100 <= status <= 599:
        return status
    return None


#: The 403 reasons that name a credit cap, and the code of each one. A Studio
#: build has a draft (STU-J3b-2b). A chat answer has none (RUN-CEIL-1).
_CAP_CODES = {"build_cap_exceeded": "credit_cap", "run_ceiling_exceeded": "answer_cap"}


#: The fixed 403 texts of ``customer_console/auth.py`` (task 6818), and the code
#: of each one. A match holds only fixed words, the slug of an app and a state of
#: ``customer_console/lifecycle.py``. So a log line can hold the match.
#: Fence: ``tests/unit/test_chat_refusal_reason.py`` reads the Console's texts.
_REFUSAL_TEXTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"this member holds no [a-z0-9_-]{1,40} seat(?![a-z0-9_-])"), "no_seat"),
    (re.compile(r"organization is (?:suspended|cancelled|deleted)(?![a-z0-9_-])"), "org_suspended"),
    (re.compile(r"no organization for this member(?![a-z0-9_-])"), "no_org"),
)

#: Two more fixed 403 texts of the Console, for the log only. The box key is at
#: fault, so the card keeps ``permission``.
_LOG_ONLY_TEXTS = (
    "deployment key lacks",
    "a deployment key must send a PROVEN member",
)

#: The form of a ``reason`` word. Any other value never reaches a log line.
_REASON_WORD = re.compile(r"[a-z_]{1,40}")


def _reason_in(raw: Any) -> str | None:
    """The ``reason`` of one body: at the top, under ``detail`` or ``error``."""
    if not isinstance(raw, dict):
        return None
    for node in (raw, raw.get("detail"), raw.get("error")):
        if isinstance(node, dict) and isinstance(node.get("reason"), str):
            return node["reason"]
    return None


def _reason_of(exc: BaseException) -> str | None:
    """The ``reason`` slug in the body of a 403, or None with no body.

    Reads ``exc.body`` (the OpenAI SDK), then ``exc.detail`` (FastAPI).
    """
    return _reason_in(getattr(exc, "body", None)) or _reason_in(getattr(exc, "detail", None))


def _refusal_text(raw: Any) -> tuple[str, str] | None:
    """The fixed text and the code of a 403 body ``{"detail": "<text>"}``."""
    detail = raw.get("detail") if isinstance(raw, dict) else None
    if isinstance(detail, str):
        for text, code in _REFUSAL_TEXTS:
            found = text.match(detail)
            if found:
                return found.group(0), code
    return None


def org_is_closed(status: int, body: Any) -> bool:
    """True only for the Console's fixed 403 that says that the organization is
    closed for AI (task 6836). Any other answer proves nothing about its state."""
    found = _refusal_text(body) if status == 403 else None
    return found is not None and found[1] == "org_suspended"


def known_refusal(status: int, body: Any) -> str:
    """What a log line may say about a Router refusal (task 6818).

    A fixed 403 text, or the ``reason`` word of a 402 or a 403 in the form that
    ``deploy/gcp/ops_logs.py`` reads, or ``other``. 🔴 Never the body itself:
    a 400 of a model vendor can quote the words of a member.
    """
    reason = _reason_in(body) if status in (402, 403) else None
    if reason and _REASON_WORD.fullmatch(reason):
        return str({"reason": reason})
    if status != 403:
        return "other"
    found = _refusal_text(body)
    if found:
        return found[0]
    detail = body.get("detail") if isinstance(body, dict) else None
    if isinstance(detail, str):
        return next((t for t in _LOG_ONLY_TEXTS if detail.startswith(t)), "other")
    return "other"


def credits_refused(exc: BaseException) -> bool:
    """True when the organization has no AI credits: a 402 of the Router.

    ``RoutedRefusal`` holds its status in ``status``, and an agent run keeps the
    failure in ``original``. A route then says the reason, not "unavailable".

    🔴 Another 402 is not ours: a model vendor, or a connector of the customer.
    So the Router must be the one that says it, by its type or by its reason.

    Aroh only: Metorite keeps its answers as they are (Ishaan, 2026-12-29).
    """
    from acb_common.brand import current_brand

    if current_brand().key != "aroh":
        return False
    from acb_llm.routed import RoutedRefusal  # routed imports us

    def ours(e: BaseException) -> bool:
        if isinstance(e, RoutedRefusal):
            return e.status == 402
        return _status_of(e) == 402 and (
            _reason_of(e) == "insufficient_credits"
            or getattr(e, "detail", None) == OUT_OF_CREDITS
        )

    chain = _chain(exc)
    original = getattr(exc, "original", None)
    if isinstance(original, BaseException):
        chain += _chain(original)
    return any(ours(e) for e in chain)


def refusal_code(status: int, body: Any) -> str:
    """The code of a Router refusal, from its status and its body.

    A 403 has more than one cause: a credit cap, no seat, a closed organization.
    The ``reason`` or the fixed text of the body names the cause. A caller that
    holds a ``routed.RoutedRefusal`` passes its ``status`` and its ``body``.
    """
    if status == 403:
        cap = _CAP_CODES.get(_reason_in(body) or "")
        found = _refusal_text(body)
        return cap or (found[1] if found else classify_status(status))
    return classify_status(status)


def _code_of(exc: BaseException) -> str | None:
    """The code ONE exception names by itself, or None when it names none."""
    if isinstance(exc, asyncio.CancelledError):
        return "cancelled"
    status = _status_of(exc)
    if status is not None:
        if status == 403:
            cap = _CAP_CODES.get(_reason_of(exc) or "")
            found = _refusal_text(getattr(exc, "body", None))
            return cap or (found[1] if found else classify_status(status))
        return classify_status(status)
    if "ContentFilter" in type(exc).__name__:
        return "model_refused"
    # The OpenAI SDK's errors, by class NAME in the MRO. Importing the SDK
    # here would be a vendor import (tests/unit/test_no_direct_ai_vendor_calls
    # refuses one in this package), and a name check needs no import.
    # APITimeoutError IS an APIConnectionError, so it is asked first.
    mro = {k.__name__ for k in type(exc).__mro__}
    if "APITimeoutError" in mro:
        return "timeout"
    if "APIConnectionError" in mro:
        return "connection"
    try:
        import httpx

        # TimeoutException IS a TransportError, so it is asked first.
        if isinstance(exc, httpx.TimeoutException):
            return "timeout"
        if isinstance(exc, httpx.TransportError):
            return "connection"
    except ImportError:  # pragma: no cover - httpx is a dependency
        pass
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, ConnectionError):
        return "connection"
    return None


def classify_run_error(exc: BaseException) -> str:
    """The code for a failed run. Always one of :data:`RUN_ERROR_CODES`.

    It walks the wrappers outermost first, and the first link that names a
    code wins. A failure no link names is ``unknown``. It never raises,
    because it runs inside an error path.
    """
    try:
        for cur in _chain(exc):
            code = _code_of(cur)
            if code is not None:
                return code
    except Exception:
        pass
    return "unknown"


#: The codes of a budget refusal (task 6368). Each one ends the turn: no retry,
#: no recovery call, no repair, and the sibling sub-runs stop
#: (``acb_llm.budget_stop``).
BUDGET_CODES: frozenset[str] = frozenset({"credits", "answer_cap", "credit_cap"})


def budget_code(exc: BaseException | None) -> str | None:
    """The budget code that *exc* carries anywhere in its chain, or None.

    It reads every link, not only the first link that names a code. So a
    402 inside a ``ChatClientException`` or under an ``AgentRunError`` is
    found. It never raises.
    """
    if exc is None:
        return None
    try:
        for cur in _chain(exc):
            code = _code_of(cur)
            if code in BUDGET_CODES:
                return code
    except Exception:
        pass
    return None


def run_ref(run_id: str | None = None) -> str:
    """A short id the member can read out. Always eight hex characters.

    The first eight of a UUID run id, because every executor log line already
    carries the run id. A fresh id with no run id.

    ⚠️ A caller can choose the run id (``req.run_id``), and the ref leaves the
    box. So an id that is not a UUID gives the start of its hash, never a piece
    of itself. The same id always gives the same ref, so the lines agree.
    """
    raw = str(run_id or "").strip()
    if not raw:
        return uuid.uuid4().hex[:8]
    try:
        return uuid.UUID(raw).hex[:8]
    except ValueError:
        return hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()[:8]


def run_error_event(
    exc: BaseException | None = None,
    *,
    run_id: str | None = None,
    code: str | None = None,
    message: str | None = None,
    where: str = "",
) -> dict[str, Any]:
    """The AG-UI ``RUN_ERROR`` frame for a failed run, with ``code`` and ``ref``.

    Pass the exception and the code comes from :func:`classify_run_error`.
    Pass ``code`` for a failure the caller names itself (the idle watchdog is
    ``timeout``). A code outside the vocabulary becomes ``unknown``.

    It logs one ``run_error`` line with the ref, the code and the exception
    type, so the ref the member reads out finds the failure. It never logs the
    message, because a refused request can quote the member's own words.
    """
    if code is None:
        code = classify_run_error(exc) if exc is not None else "unknown"
    if code not in RUN_ERROR_CODES:
        code = "unknown"
    if code in BUDGET_CODES:
        # Task 6368: the turn stops, so no sibling and no parent sends again.
        with contextlib.suppress(Exception):
            from acb_llm import budget_stop

            budget_stop.note(code)
    ref = run_ref(run_id)
    text = message if message is not None else (str(exc) if exc is not None else "")
    # Logging must not fail the error path.
    with contextlib.suppress(Exception):
        _log.warning(
            "run_error",
            code=code,
            ref=ref,
            run_id=run_id or None,
            error_type=type(exc).__name__ if exc is not None else None,
            where=where or None,
        )
    event: dict[str, Any] = {
        "type": "RUN_ERROR",
        "message": text[:_MESSAGE_CHARS],
        "code": code,
        "ref": ref,
    }
    if exc is not None:
        # For logs, tests and replays: the class that failed. The chat route
        # does not forward it, so no member reads a class name.
        event["error_type"] = type(exc).__name__
    if run_id:
        event["runId"] = run_id
    return event
