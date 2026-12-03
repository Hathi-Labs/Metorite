"""Why a WhatsApp send failed, for the retry rule. The ONE classification.

Reach (``gateway/reach/whatsapp.py``, the review of RE-5 fix round 1, P2)
and the org send function (``gateway/routes/whatsapp/org_send.py``, WS-WB
WB-1c) both read it. It lives here because no module outside ``reach/``
may import ``gateway.reach.whatsapp`` (``tests/unit/test_reach_requests.py``).
"""

from __future__ import annotations

import httpx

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
