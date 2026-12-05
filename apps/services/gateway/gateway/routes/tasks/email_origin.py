"""The origin of a task, as one member may read it (task 5134, D-EM-4).

``pm_tasks.origin`` (migration 211) is a fact about the work, so every member
who reads a shared task reads the same column. For a task that an email
capture made, the column holds the mail: ``account_id``, ``email_id``,
``thread_id``, ``subject``, ``from_name``, ``from_email``, and for a reply
commitment ``body`` and ``commitment``. D-EM-4 says a mailbox is private to
the member who connects it. So a reader who does not own the mailbox must not
read any of those keys.

**Two steps.**

1. :func:`public_origin` is sync, and the projection calls it on each row.
   An email origin becomes ``{"kind": "email"}`` and nothing else (a
   whitelist). It fails closed: a key that a later capture adds is stripped
   too. A non-email origin passes through, less any mail key.
2. :func:`reveal_owned_origins` is async. It runs ONE query for the whole
   page, on the caller's own session (R5), and gives the full origin back
   only on the rows whose mailbox the viewer owns. Owner means
   ``LOWER(email_accounts.user_id) = LOWER(viewer)``, the rule of
   ``email_link._closer_owns_mailbox``. Any error leaves the stripped form.

A caller that skips step 2 shows the owner the stripped form. That is the
safe failure. A caller that skips step 1 cannot exist, because step 1 is in
the one projection (``personal._project_task``).

Fences: ``tests/unit/test_my_task_email_origin_r8.py`` (R8, every read
route) and ``tests/unit/test_my_task_email_origin.py`` (the rule, and the
source fence on each call site of ``_project_task``).
"""

from __future__ import annotations

import json
from typing import Any

from acb_common import get_logger
from sqlalchemy import text

_log = get_logger("gateway.tasks.email_origin")

#: The kind of an origin that an email capture writes.
EMAIL_KIND = "email"

#: The keys of an email origin that a non-owner may read. Only the kind.
PUBLIC_EMAIL_KEYS: frozenset[str] = frozenset({"kind"})

#: The keys that hold mail data. A non-email origin that holds one loses it.
#: ``commitment`` is not here: it is a flag that WhatsApp capture writes too.
MAIL_KEYS: frozenset[str] = frozenset({
    "account_id", "email_id", "thread_id", "message_id", "subject",
    "from_name", "from_email", "to", "cc", "bcc", "body", "snippet",
    "reply_to_message_id",
})

#: The page's email rows whose mailbox the viewer owns. The account id is
#: compared as text, so an odd value matches no row and raises nothing.
#: ``a.organization_id = t.organization_id`` holds the tenant beside RLS.
_OWNED_SQL = (
    "SELECT CAST(t.id AS text) AS id, t.origin AS origin"
    "  FROM pm_tasks t"
    "  JOIN email_accounts a"
    "    ON CAST(a.id AS text) = lower(btrim(t.origin->>'account_id'))"
    "   AND a.organization_id = t.organization_id"
    " WHERE t.id = ANY(CAST(:ids AS uuid[]))"
    "   AND lower(btrim(t.origin->>'kind')) = 'email'"
    # private-only: the owner of the mailbox, as email_link._closer_owns_mailbox.
    "   AND LOWER(a.user_id) = LOWER(:viewer)"
)


def _decode(origin: Any) -> dict[str, Any] | None:
    """The origin as a dict, or None for nothing and for a value that is not
    a JSON object (asyncpg gives jsonb as text over ``text()``)."""
    if isinstance(origin, str):
        try:
            origin = json.loads(origin)
        except ValueError:
            return None
    return origin if isinstance(origin, dict) else None


def is_email_origin(origin: dict[str, Any]) -> bool:
    return str(origin.get("kind") or "").strip().lower() == EMAIL_KIND


def public_origin(origin: Any) -> dict[str, Any] | None:
    """The origin that any reader of the task may see.

    * None, or a value that is not a JSON object: None.
    * An email origin: ``{"kind": "email"}`` only.
    * Any other kind: the origin, less each key of :data:`MAIL_KEYS`.
    """
    data = _decode(origin)
    if data is None:
        return None
    if is_email_origin(data):
        return {"kind": EMAIL_KIND}
    if MAIL_KEYS.isdisjoint(data):
        return data
    return {k: v for k, v in data.items() if k not in MAIL_KEYS}


def _is_stripped_email(origin: Any) -> bool:
    return isinstance(origin, dict) and origin == {"kind": EMAIL_KIND}


async def reveal_owned_origins(
    db: Any, viewer_email: str, tasks: list[dict[str, Any]],
) -> None:
    """Give the full origin back on each task of *tasks* whose mailbox
    *viewer_email* owns. One query for the page, on *db*, the request's own
    tenant session. *viewer_email* comes from the session, never from input.

    It changes nothing on any error. The rows keep the stripped form."""
    viewer = (viewer_email or "").strip()
    if not viewer:
        return
    wanted = [str(t["id"]) for t in tasks
              if t.get("id") and _is_stripped_email(t.get("origin"))]
    if not wanted:
        return
    try:
        # A savepoint, so a failed read does not end the caller's transaction.
        async with db.begin_nested():
            rows = (await db.execute(
                text(_OWNED_SQL), {"ids": wanted, "viewer": viewer},
            )).fetchall()
    except Exception as exc:
        _log.warning("tasks.email_origin.reveal_failed", error=str(exc)[:200])
        return
    owned: dict[str, dict[str, Any]] = {}
    for row in rows:
        full = _decode(getattr(row, "origin", None))
        if full is not None and is_email_origin(full):
            owned[str(row.id)] = full
    for task in tasks:
        full = owned.get(str(task.get("id")))
        if full is not None:
            task["origin"] = full
