"""CRX-1b (task 2734): the module routes that the two module tools of the CRM
agent send, for the hermetic CRM agent tests.

The shapes are the shapes of ``routes/crm/own_modules.py``. :func:`module_answer`
answers each call of these routes and :data:`NOT_MINE` for every other call, so
a test responder can put it in its chain of shared fakes. ``GET /crm/mode`` is
answered by ``_crm_form_fakes.form_answer``, with ``modules`` on.
"""

from __future__ import annotations

from typing import Any

#: What :func:`module_answer` gives for a call that is not one of these.
NOT_MINE = object()

MODULE_ID = "m_event_sign_ups"

OWN_MODULE: dict[str, Any] = {
    "api_name": MODULE_ID, "label": "Event sign-ups", "singular_label": "Event sign-ups",
    "count": 2, "own": True,
}
FIELD_DEFS: list[dict[str, Any]] = [
    {"key": "stage", "label": "Stage", "type": "select", "options": ["New", "In progress", "Done"]},
    {"key": "contact", "label": "Contact", "type": "lookup"},
    {"key": "company_size", "label": "Company size", "type": "number"},
]


def module_answer(call: dict) -> Any:
    """The answer of one of these routes, or :data:`NOT_MINE`."""
    path, method, body = call["path"], call["method"], call.get("json") or {}
    if path == "/crm/modules" and method == "GET":
        return [OWN_MODULE]
    if path == "/crm/modules" and method == "POST":
        return {**OWN_MODULE, "label": body.get("name"), "count": 0,
                "stages": body.get("stages") or ["New", "In progress", "Done"]}
    records = f"/crm/modules/{MODULE_ID}/records"
    if path == records and method == "GET":
        return {"rows": [], "total": 0, "field_defs": FIELD_DEFS}
    if path == records and method == "POST":
        return {"record": {"id": "r1", "name": body.get("name"),
                           "fields": {"stage": (body.get("fields") or {}).get("stage")}}}
    return NOT_MINE
