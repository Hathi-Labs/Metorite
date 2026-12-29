"""The rules of a sign-in code by mail: the ONE set of numbers (OPC-PK-1a).

Spec: ``project-docs/specs/operator_passkey_signin.md`` §8.1. The numbers are
the owner's answer B3 of 2026-08-23 (``customer_console.md`` §CP-2d).

Two planes send a code by mail. Each one has its own database, its own SQL and
its own lock, so the SQL stays there:

* ``acb_auth.email_otp`` holds the code of a customer, in the tenant plane.
* The Customer Console holds the code of an operator, from OPC-PK-1b on.

Each plane reads its numbers here, so their limits cannot differ. This module
is pure: no database, no I/O and no import of a plane. The Console may not
import ``acb_auth``, and that is why these names are here.

⚠️ ``acb_auth.email_otp`` runs the live sign-in of the customers. A change of
a value here changes that sign-in on both brands.

Fence: ``tests/unit/test_otp_rules_seam.py`` pins each value.
"""
from __future__ import annotations

__all__ = [
    "SEND_MAX_PER_WINDOW",
    "SEND_WINDOW_S",
    "VERIFY_MAX_ATTEMPTS",
    "VERIFY_WINDOW_S",
    "canonical_identifier",
    "send_allowed",
    "try_allowed",
]

#: Verification attempts allowed per identifier per :data:`VERIFY_WINDOW_S`.
#: The Nth+1 attempt is refused **even when the code is correct**. The fence of
#: each plane asserts that property by name.
VERIFY_MAX_ATTEMPTS = 5

#: The verification window, in seconds (10 minutes). It is anchored on the last
#: attempt and not on the creation of the code. The limit is about guessing, and
#: a guesser who waits for the code to age out has not earned a fresh budget.
VERIFY_WINDOW_S = 10 * 60

#: Code sends allowed per identifier per :data:`SEND_WINDOW_S`.
SEND_MAX_PER_WINDOW = 3

#: The send window, in seconds (1 hour).
SEND_WINDOW_S = 60 * 60


def canonical_identifier(identifier: str | None) -> str:
    """The one canonical form of an OTP identifier: ``lower(btrim(...))``.

    A plane applies it on the way in AND returns it on the way out, so
    ``Alice@x.com`` and ``alice@x.com`` share one budget and not two.
    ``@auth/core``'s own ``defaultNormalizer`` already lowercases and trims, so
    this agrees with it by construction. The callback's comparison
    ``invite.identifier !== paramIdentifier`` therefore still matches.
    """
    return (identifier or "").strip().lower()


def send_allowed(count: int) -> bool:
    """True when an identifier with *count* sends in the window may send again."""
    return count < SEND_MAX_PER_WINDOW


def try_allowed(count: int) -> bool:
    """True when an identifier with *count* tries in the window may try again."""
    return count < VERIFY_MAX_ATTEMPTS
