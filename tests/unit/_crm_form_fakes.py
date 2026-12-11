"""CRM-M10 S10b (task 5352): the form routes that the seven form writes of
the CRM agent send, for the hermetic CRM agent tests.

The shapes are the shapes of ``routes/crm/forms.py``: ``form_out`` for one
form, the list page, and ``{"token"}`` for a rotate. :func:`form_answer`
answers each of these calls and :data:`NOT_MINE` for every other call, so a
test responder can put it in its chain of shared fakes.

``GET /crm/mode`` answers a Native CRM with ``forms`` on, as the route does
for an org on ``CRM_FORMS_ORGS``. Each form answer of a live form carries its
token, as the route does. No tool output may print it
(``test_crm_form_write_tools.py``).
"""

from __future__ import annotations

import copy
from typing import Any

#: What :func:`form_answer` gives for a call that is not one of these.
NOT_MINE = object()

FORM_ID = "5e1d2c3b-4a59-4687-9a1b-2c3d4e5f6a7b"
TOKEN = "tok-s10b-LIVE-0123456789abcdef"

FORM: dict[str, Any] = {
    "id": FORM_ID, "name": "Demo request", "target": "lead",
    "lead_pipeline_id": None, "deal_pipeline_id": None, "deal_stage_id": None,
    "fields": [
        {"key": "email", "label": "Email", "type": "email", "required": True,
         "placeholder": None, "options": None,
         "maps_to": {"target_id": "lead", "field_key": "email"}},
    ],
    "owner_rule": {"kind": "member", "email": "sales@fracktal.in"},
    "allowed_origins": [], "thank_you": {"kind": "message", "text": "Thanks"},
    "show_marketing_box": True, "source_tags": ["website"], "daily_cap": 500,
    "privacy_contact": "privacy@fracktal.in", "campaign_id": None, "closes_at": None,
    "status": "live", "version": 3, "token": TOKEN, "submissions_total": 2,
    "created_by": "sales@fracktal.in", "created_at": "2026-12-01T10:00:00+00:00",
    "updated_at": "2026-12-02T10:00:00+00:00",
}

_PATH = f"/crm/forms/{FORM_ID}"
_MOVES = {"publish": "live", "pause": "paused", "close": "closed"}


def form_answer(call: dict) -> Any:
    """The answer of one of these routes, or :data:`NOT_MINE`."""
    path, method, body = call["path"], call["method"], call.get("json") or {}
    if method == "GET" and path == "/crm/mode":
        return {"mode": "native", "forms": True, "modules": True}
    if method == "GET" and path == "/crm/forms":
        return {"items": [{"id": FORM_ID, "name": FORM["name"], "status": "live"}],
                "next_cursor": None}
    if method == "POST" and path == "/crm/forms":
        return {**copy.deepcopy(FORM), **body, "status": "draft", "version": 1,
                "token": None}
    if path == _PATH and method == "GET":
        return copy.deepcopy(FORM)
    if path == _PATH and method == "PATCH":
        return {**copy.deepcopy(FORM), **body, "version": FORM["version"] + 1}
    if path == _PATH and method == "DELETE":
        return None
    if method == "POST" and path.startswith(_PATH + "/"):
        act = path.rsplit("/", 1)[-1]
        if act == "rotate-token":
            return {"token": TOKEN + "-new"}
        if act == "module":  # WF-2d: the form, and the module that it feeds now
            made = {"target_id": "m_0123456789ab", "label": body.get("name"), "fields": []}
            return {"form": {**copy.deepcopy(FORM), "target": made["target_id"]}, "target": made}
        if act in _MOVES:
            return {**copy.deepcopy(FORM), "status": _MOVES[act]}
    return NOT_MINE
