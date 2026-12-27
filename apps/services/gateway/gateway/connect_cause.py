"""Why a connect did not finish (``onboarding.md`` §12.5, OB-16b).

The calendar and the Google Drive connects write three log lines:

* ``connect.started``: the member went to the provider.
* ``connect.finished``: the account is saved.
* ``connect.failed``, with a ``cause``: ``declined``, ``admin_blocked``,
  ``expired`` or ``failed``. ``reason`` holds the plain code behind it.

**Abandoned** has no line of its own, because nothing calls us when a member
closes the page of the provider. Google also shows an admin block on its own
page and sends nobody back. The three lines carry one ``attempt``. An attempt with
``started`` and no other line after ten minutes, the life of a state, is an
abandoned one.

A line holds no address, no token and no state. ``attempt`` is a short hash of
the signed state. The mail connect keeps its own line, ``email.oauth_bounced``.

Fence: ``tests/unit/test_connect_cause.py``.
"""

from __future__ import annotations

import hashlib
import re

from acb_common import get_logger

_log = get_logger("gateway.connect_cause")

DECLINED = "declined"
ADMIN_BLOCKED = "admin_blocked"
EXPIRED = "expired"
FAILED = "failed"

#: The codes of the two callbacks, and of the providers. ``scope_missing`` means
#: that the member cleared a permission on the consent page.
_CAUSES = {
    "consent_declined": DECLINED,
    "access_denied": DECLINED,
    "scope_missing": DECLINED,
    "admin_consent": ADMIN_BLOCKED,
    "admin_consent_required": ADMIN_BLOCKED,
    "admin_policy_enforced": ADMIN_BLOCKED,
    "org_internal": ADMIN_BLOCKED,
    "expired": EXPIRED,
}

#: The provider writes the reason, so only a plain code reaches the log.
_CODE = re.compile(r"[a-z0-9_]{1,64}")


def cause_of(reason: str | None) -> str:
    """One of the causes. A code that this file does not know is ``failed``."""
    return _CAUSES.get((reason or "").strip().lower(), FAILED)


def _attempt(state: str | None) -> str | None:
    return hashlib.sha256(state.encode()).hexdigest()[:12] if state else None


def started(surface: str, provider: str, state: str) -> None:
    _log.info("connect.started", surface=surface, provider=provider, attempt=_attempt(state))


def finished(surface: str, provider: str, state: str | None) -> None:
    _log.info("connect.finished", surface=surface, provider=provider, attempt=_attempt(state))


def failed(surface: str, provider: str, state: str | None, reason: str | None) -> None:
    raw = (reason or "").strip().lower()
    _log.warning(
        "connect.failed", surface=surface, provider=provider, attempt=_attempt(state),
        cause=cause_of(raw), reason=raw if _CODE.fullmatch(raw) else "not_a_code")


def note_expired(
    surface: str, provider: str, state: str | None, *, purpose: str, org: str, member: str,
) -> bool:
    """Write the ``expired`` line when *state* is our own state of this member and
    only its time is over. It opens nothing: the caller refused the state before.

    A forged state, and a state of another member, write no line here."""
    from gateway.routes.email.transport.signing import verify_state

    if verify_state(state, purpose=purpose) is not None:
        return False
    # The clock at zero leaves each other check of the state in place.
    old = verify_state(state, purpose=purpose, now=0)
    if old is None or old["org"] != org or old["member"] != member:
        return False
    failed(surface, provider, state, EXPIRED)
    return True
