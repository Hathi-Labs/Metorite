"""Why a WhatsApp call failed. The ONE classification, for the retry rule
(:func:`send_failure`) and for a refused token (:func:`token_refusal`).

Reach (``gateway/reach/whatsapp.py``, the review of RE-5 fix round 1, P2)
and the org send function (``gateway/routes/whatsapp/org_send.py``, WS-WB
WB-1c) both read it. It lives here because no module outside ``reach/``
may import ``gateway.reach.whatsapp`` (``tests/unit/test_reach_requests.py``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from whatsapp_ingestion.providers.base import MediaFetchError

#: The request surely did not reach Meta, or Meta asked us to slow down
#: (429). A later pass may try again.
SEND_RETRY = "send_retry"
#: Meta refused it (another 4xx). A retry would fail the same way.
SEND_REFUSED = "send_refused"
#: A timeout, a 5xx or any other error, after which Meta may have the
#: message. A retry could send it twice, so none is made.
SEND_UNSURE = "send_unsure"


def send_failure(exc: BaseException) -> str:
    """``send_retry``, ``send_refused`` or ``send_unsure`` for *exc*. Pure."""
    if isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout)):
        return SEND_RETRY
    if isinstance(exc, httpx.HTTPStatusError):
        status = getattr(exc.response, "status_code", None)
        if status == 429:
            return SEND_RETRY
        if isinstance(status, int) and 400 <= status < 500:
            return SEND_REFUSED
    return SEND_UNSURE


# ── A refused token (WS-20 WA-C4a, whatsapp_message_manager.md §12.4.2) ─────

#: Graph's code for an access token that Meta no longer accepts. No other
#: module compares it (``tests/unit/test_wa_reauth.py``).
_TOKEN_REFUSED_CODE = 190


@dataclass(frozen=True)
class TokenRefusal:
    """Meta refused the token itself. ``subcode`` is a number or None. No one
    read the meaning of the subcodes [GAP], so nothing decides on it."""
    code: int
    subcode: int | None = None


def _number(value: Any) -> int | None:
    """*value* when it is a whole number, else None. A text is a text of Meta,
    so it never leaves this module."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def graph_error_numbers(response: Any) -> tuple[int | None, int | None]:
    """``(code, subcode)`` of a Graph answer with a 4xx status, else two
    None. It gives numbers only, never the text of Meta. It never raises."""
    status = getattr(response, "status_code", None)
    if not isinstance(status, int) or not 400 <= status < 500:
        return None, None
    try:
        body = response.json()
    except Exception:  # no JSON, or a body that was not read
        return None, None
    err = body.get("error") if isinstance(body, dict) else None
    if not isinstance(err, dict):
        return None, None
    return _number(err.get("code")), _number(err.get("error_subcode"))


def token_refusal(exc: BaseException | None) -> TokenRefusal | None:
    """The refusal when *exc* proves that Meta refused the token, else None.

    The one proof is a 4xx answer of Graph with ``error.code`` 190, for any
    subcode or none. HTTP 401 alone is no proof. ``type`` alone is no proof
    either, because Meta puts ``OAuthException`` on many other errors."""
    if isinstance(exc, MediaFetchError):
        code, subcode = exc.meta_code, exc.meta_subcode
    elif isinstance(exc, httpx.HTTPStatusError):
        code, subcode = graph_error_numbers(exc.response)
    else:
        return None
    return TokenRefusal(code, subcode) if code == _TOKEN_REFUSED_CODE else None
