"""P-3f (task 3956): the business rules, the saved views and the weekly
digests, for the hermetic CRM agent tests.

The shapes are the shapes of ``GET /crm/rules`` (``routes/crm/rules.RulesOut``),
``GET /crm/views`` (``routes/crm/views.ViewOut``) and ``GET /crm/digests``
(``routes/crm/digests.DigestsResponse``). :func:`rules_views_answer` answers
each of those routes and their writes, and :data:`NOT_MINE` for every other
call, so a test responder can put it first.
"""

from __future__ import annotations

import copy
from typing import Any

#: The ids of the two rules and the one view.
ORG_RULE = "a0000000-0000-4000-8000-000000000001"
MY_RULE = "a0000000-0000-4000-8000-000000000002"
MY_VIEW = "b0000000-0000-4000-8000-000000000001"

#: What :func:`rules_views_answer` gives for a call that is not one of these.
NOT_MINE = object()

RULES: dict[str, Any] = {
    "can_admin": True,
    "rules": [
        {"id": ORG_RULE, "scope": "org", "slug": "all-amounts-net-of-gst",
         "body": "All amounts net of GST", "editable": True, "by": "Veena Rao",
         "at": "2026-11-20T10:00:00+00:00", "origin": "settings"},
        {"id": MY_RULE, "scope": "me", "slug": "ip-is-our-real-earning",
         "body": "IP is our real earning", "editable": True, "by": "Sales",
         "at": "2026-11-21T10:00:00+00:00", "origin": "chat"},
    ],
}

VIEWS: list[dict[str, Any]] = [
    {"id": MY_VIEW, "entity": "deals", "name": "Big pumps", "owner_email": "sales@fracktal.in",
     "shared": False, "layout": "list", "filters": {"q": "pump"}, "sort": None,
     "columns": None, "pipeline_id": None, "position": 0, "mine": True,
     "skipped_filters": [], "can_admin": False, "created_at": "2026-11-20T10:00:00+00:00",
     "updated_at": "2026-11-20T10:00:00+00:00"},
]

DIGESTS: dict[str, Any] = {"digests": [
    {"week_start": "2026-11-16", "week_end": "2026-11-22", "numbers": {"won": 3},
     "text": "You won 3 deals this week.", "created_at": "2026-11-23T05:00:00+00:00",
     "stored_at": "2026-11-23T05:00:00+00:00"},
]}


async def said(words: str, fn: Any) -> Any:
    """``await fn()`` in a run whose member typed *words*. The executor binds
    the same key for each run (``member_message``, CRM-Q29), and the guard of
    a rule reads it (``crm_tools._member_words``)."""
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    with artifact_context_scope():
        bind_artifact_context(member_message=words)
        return await fn()


def rules_views_answer(call: dict) -> Any:
    """The answer of one rules, views or digests route, or :data:`NOT_MINE`."""
    path, method, body = call["path"], call["method"], call["json"] or {}
    if path == "/crm/rules" and method == "GET":
        return copy.deepcopy(RULES)
    if path == "/crm/rules" and method == "POST":
        return {"id": "a0000000-0000-4000-8000-000000000009", "scope": body.get("scope"),
                "slug": "new-rule", "body": body.get("body"), "editable": True,
                "by": "Sales", "at": "2026-11-30T10:00:00+00:00", "origin": "settings"}
    if path.startswith("/crm/rules/") and method == "PATCH":
        return {**RULES["rules"][0], "id": path.rsplit("/", 1)[-1], **body}
    if path.startswith("/crm/rules/") and method == "DELETE":
        return {"id": path.rsplit("/", 1)[-1], "removed": True}
    if path == "/crm/views" and method == "GET":
        entity = (call.get("params") or {}).get("entity")
        return [copy.deepcopy(v) for v in VIEWS if v["entity"] == entity]
    if path == "/crm/views" and method == "POST":
        return {**VIEWS[0], "id": "b0000000-0000-4000-8000-000000000009", **body}
    if path.startswith("/crm/views/") and method == "PATCH":
        return {**VIEWS[0], **body}
    if path.startswith("/crm/views/") and method == "DELETE":
        return {"deleted": path.rsplit("/", 1)[-1]}
    if path == "/crm/digests" and method == "GET":
        return copy.deepcopy(DIGESTS)
    return NOT_MINE
