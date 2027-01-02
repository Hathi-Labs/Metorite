"""The answer of a fake session to the lock of one draft send (task 5642).

``POST /email/drafts/send`` takes ``drafting.DRAFT_SEND_LOCK_SQL`` before it
reads the draft row (``email_app_master_plan.md`` §18.9.2). A fake session of
a hermetic fence answers that statement through :func:`draft_lock_answer`, so
the lock is FREE there and the fence reaches the code that it tests. The lock
itself is fenced in ``test_late_card_send.py`` (a held lock answers 409 and
reads no row) and on a real Postgres in ``test_late_card_send_r8.py``.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any


def draft_lock_answer(statement: Any) -> SimpleNamespace | None:
    """A free lock when *statement* is the lock of a draft send, a free claim
    when it is a statement of ``draft_claim``, else None."""
    from gateway.routes.email.automation.drafting import DRAFT_SEND_LOCK_SQL

    if "email_draft_sends" in str(statement):  # the stored claim (slice 5)
        found = None if str(statement).startswith("SELECT") else ("token",)
        return SimpleNamespace(scalar=lambda: found, fetchone=lambda: found,
                               first=lambda: found)
    if " ".join(str(statement).split()) != " ".join(DRAFT_SEND_LOCK_SQL.split()):
        return None
    return SimpleNamespace(scalar=lambda: True, fetchone=lambda: (True,),
                           first=lambda: (True,))
