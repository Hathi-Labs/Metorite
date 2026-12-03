"""Task 3952: one form and one lead conversion map, for the hermetic CRM agent tests.

The shapes are the shapes of ``GET /crm/fields/{entity}?layout=1``
(``routes/crm/fields.FieldLayout``) and of ``GET /crm/conversion-mapping``
(``routes/crm/convert_mapping.ConversionMapping``). :func:`studio_answer`
answers each studio and map route, and :data:`NOT_STUDIO` for every other
call, so a test responder can put it first.
"""

from __future__ import annotations

import copy
from typing import Any
from uuid import uuid4

#: The two sections of each form.
SEC_MAIN = str(uuid4())
SEC_MORE = str(uuid4())

#: What :func:`studio_answer` gives for a call that is no studio call.
NOT_STUDIO = object()

#: The state of the studio for the next read: the flag, the admin bit, and
#: the mode that ``GET /crm/mode`` answers.
STATE: dict[str, Any] = {"studio": True, "admin": True, "mode": "native"}


def reset() -> None:
    STATE.update(studio=True, admin=True, mode="native")


def _field(key: str, label: str, kind: str, position: int, section: str | None,
           **extra: Any) -> dict[str, Any]:
    return {
        "key": key, "label": label, "type": kind, "options": None,
        "position": position, "visible": True, "source": "native",
        "section_id": section, "required": False, "help_text": None,
        "default_value": None, "lookup_target": None, "is_system": False,
        "retired": False, **extra,
    }


def layout(slug: str = "deals") -> dict[str, Any]:
    """The form of *slug*: a standard required name, a standard amount, a
    picklist Region, a text Next step in no section, and a retired Old code."""
    return {
        "entity": slug,
        "sections": [
            {"id": SEC_MAIN, "label": "Main", "position": 0},
            {"id": SEC_MORE, "label": "More", "position": 1},
        ],
        "fields": [
            _field("name", "Deal name", "text", 0, SEC_MAIN, is_system=True, required=True),
            _field("amount", "Amount", "currency", 1, SEC_MAIN, is_system=True),
            _field("region", "Region", "select", 2, SEC_MORE, options=[
                {"label": "North", "value": "north"},
                {"label": "South", "value": "south", "retired": True}]),
            _field("next_note", "Next note", "text", 3, None),
            _field("old_code", "Old code", "text", 4, SEC_MORE, retired=True),
        ],
        "studio": STATE["studio"],
        "studio_admin": STATE["studio"] and STATE["admin"] and STATE["mode"] == "native",
    }


def _cell(target: str | None, reason: str, choices: list[str],
          problem: str | None = None) -> dict[str, Any]:
    return {"target_key": target, "reason": reason, "problem": problem, "choices": choices}


#: The map: Region fills the Contact Region by auto, no Organization field,
#: and the Deal field Deal region by an explicit row. Score is skipped for a
#: Deal.
MAPPING: dict[str, Any] = {
    "fields": [
        {"key": "region", "label": "Region", "type": "select", "mapping": {
            "contact": _cell("region", "auto", ["region"]),
            "company": _cell(None, "auto", []),
            "deal": _cell("deal_region", "explicit", ["deal_region", "zone"]),
        }},
        {"key": "score", "label": "Score", "type": "number", "mapping": {
            "contact": _cell(None, "auto", ["c_score"]),
            "company": _cell(None, "auto", []),
            "deal": _cell(None, "skip", ["deal_score"]),
        }},
    ],
    "targets": {
        "contact": [
            {"key": "region", "label": "Region", "type": "select", "retired": False},
            {"key": "c_score", "label": "Contact score", "type": "number", "retired": False},
        ],
        "company": [],
        "deal": [
            {"key": "deal_region", "label": "Deal region", "type": "select", "retired": False},
            {"key": "zone", "label": "Zone", "type": "select", "retired": False},
            {"key": "deal_score", "label": "Deal score", "type": "number", "retired": False},
            {"key": "old_zone", "label": "Old zone", "type": "select", "retired": True},
        ],
    },
}


def mapping() -> dict[str, Any]:
    return copy.deepcopy(MAPPING)


def studio_answer(call: dict) -> Any:
    """The answer of a studio or a map route, or :data:`NOT_STUDIO`."""
    path, method, body = call["path"], call["method"], call.get("json") or {}
    parts = path.strip("/").split("/")
    if path == "/crm/conversion-mapping":
        return mapping()
    if len(parts) >= 3 and parts[1] == "fields" and method == "GET":
        if not (call.get("params") or {}).get("layout"):
            return NOT_STUDIO
        return layout(parts[2])
    if len(parts) >= 3 and parts[1] == "fields":
        if method == "POST":
            return {"key": "new_field", **body}
        if method == "PATCH":
            return {"key": parts[3], **body}
        if method == "DELETE":
            return {"key": parts[3], "retired": True}
    if len(parts) >= 3 and parts[1] == "field-sections":
        if method == "POST":
            return {"id": str(uuid4()), "position": 2, **body}
        if method == "PATCH":
            return {"id": parts[3], "position": 0, **body}
        if method == "DELETE":
            return {"deleted": parts[3], "moved": 2}
    if len(parts) >= 3 and parts[1] == "field-layout" and method == "PUT":
        return layout(parts[2])
    return NOT_STUDIO
