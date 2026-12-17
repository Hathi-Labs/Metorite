"""A signed-in person who is a member of no organization (task 6025).

Production, 2026-12-10: one such person reached the chat. A run answered 503,
"try again in a moment", and the browser tried 269 times in 15 minutes. No
retry fixes a missing membership, so the answer must be final.

The answer has ONE home, the ``TenantUnbound`` handler of ``gateway.main``: 403
``no_membership`` for a person, or 503 when the directory could not be read.
The 403 needs the fact ``acb_auth.identity_has_no_org``, so a bug that loses
the tenant of a real member never tells them that they are a stranger.
Two things bring every route to it:

* A route that catches each fault and answers 5xx is covered already.
  ``gateway.main._http_refusal`` reads :func:`caused_by_no_tenant`.
* A run door refuses a ROOM, and the room check keeps no cause. So the door
  calls :func:`refuse_no_membership` first.

Nothing here binds a tenant or writes a member (R5).

Fence: ``tests/unit/test_no_membership.py``.
"""
from __future__ import annotations

from acb_auth import UserContext
from acb_common.db import TenantUnbound

#: The machine reason of the answer, in the ``code`` of the body.
NO_MEMBERSHIP = "no_membership"


def lacks_membership(user: UserContext) -> bool:
    """True for a signed-in person whose identity resolves to no organization.

    A service caller has no address, so it is never a person here. An outage
    of the directory gives the same answer, so a caller that must tell the two
    apart reads ``acb_auth.identity_read_failed`` too.
    """
    email = getattr(user, "email", None) or ""
    return "@" in email and not getattr(user, "organization_id", None)


def caused_by_no_tenant(exc: BaseException) -> bool:
    """True when a ``TenantUnbound`` is behind *exc*, at any depth.

    ``raise HTTPException(503) from exc`` keeps the cause, and a plain
    ``raise`` inside an ``except`` block keeps it as the context.
    """
    seen: set[int] = set()
    at: BaseException | None = exc
    while at is not None and id(at) not in seen:
        if isinstance(at, TenantUnbound):
            return True
        seen.add(id(at))
        at = at.__cause__ or at.__context__
    return False


def refuse_no_membership(user: UserContext) -> None:
    """Raise ``TenantUnbound`` for a person who is a member of no organization."""
    if lacks_membership(user):
        raise TenantUnbound("the signed-in person is a member of no organization")
