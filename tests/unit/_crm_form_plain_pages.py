"""The plain pages of a web form, for the golden of WF-4 (task 5900, LP-1).

A landing page is a form with parts around it. So the page of each OTHER form
must stay byte for byte as it was before landing pages existed. The golden
file ``tests/unit/golden/crm_form_plain_pages.json`` holds the SHA-256, the
length and the CSP of each case. It came from commit 3233edb444, before the
first change of a renderer. The nonce and the fill time differ on each read, so
:func:`cases` writes one letter in their place.

``test_crm_form_landing.py`` reads the golden three times: with no landing,
with a landing and the flag off, and with a landing in an embed or in a form
that is not open.

A change of the plain page changes the public form of each customer. When it
is a decision, write the golden again in the same commit:

    CRM_FORM_PLAIN_WRITE=1 uv run pytest tests/unit/test_crm_form_landing.py -k no_landing
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from gateway.routes.crm import form_design, form_page, form_preview

from tests.unit.test_crm_public_form import ORG_NAME, _form

GOLDEN = Path(__file__).parent / "golden" / "crm_form_plain_pages.json"

#: The design of the cases that have one. The look is a key of the case.
DESIGN = {"headline": "Get a <quote>", "intro": "We answer in a day.", "button": "Ask us",
          "corners": "round", "color": "#1a7f5a"}
PNG = "data:image/png;base64,iVBORw0KGgo="

#: name -> (the keys of the form, the query). Each is read through the door.
DOOR_CASES: dict[str, tuple[dict[str, Any], str]] = {
    "plain": ({}, ""),
    **{f"look-{look}": ({"design": {**DESIGN, "look": look}}, "") for look in form_design.LOOKS},
    "two-columns": ({"design": {**DESIGN, "columns": 2}}, ""),
    "clear": ({"design": {"background": "clear"}}, ""),
    "logo": ({"design": {"logo": True, "look": "soft"}}, ""),
    "tag": ({}, "?tag=stall&utm_source=x&page_url=https://shop.test/p"),
    "embed": ({"design": DESIGN}, "?embed=1&origin=https://shop.test"),
    "embed-listed": ({"allowed_origins": ["https://shop.test"]},
                     "?embed=1&origin=https://shop.test"),
    "closed": ({"status": "closed", "design": DESIGN}, ""),
    "past": ({"closes_at": datetime(2020, 1, 1, tzinfo=UTC)}, ""),
    "paused": ({"status": "paused"}, ""),
    "no-contact": ({"privacy_contact": None}, ""),
    "closed-embed": ({"status": "closed"}, "?embed=1"),
}
#: The cases where a landing page never shows, with the flag on too.
NEVER = ("embed", "embed-listed", "closed", "past", "paused", "no-contact", "closed-embed")


def row_of(page: str, csp: str) -> dict[str, Any]:
    """The row of the golden of one page, with no nonce and no fill time."""
    page = re.sub(r'nonce="[^"]+"', 'nonce="N"', page)
    page = re.sub(r"nonce-[^&']+(&#x27;|')", r"nonce-N\1", page)
    page = re.sub(r'"ft":"[^"]*"', '"ft":"F"', page)
    data = page.encode("utf-8", "replace")
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
            "csp": re.sub(r"nonce-[^']+'", "nonce-N'", csp)}


def door_case(world: Any, monkeypatch: Any, name: str, **over: Any) -> dict[str, Any]:
    """The row of one case, read through the door. *over* adds keys to the form."""
    async def logo(_db: Any, _org: Any, alt: str, design: Any) -> Any:
        return form_design.Logo(PNG, alt) if design.get("logo") else None

    monkeypatch.setattr(form_design, "read_logo", logo)
    keys, query = DOOR_CASES[name]
    res = world.client.get(f"/f/{world.add(_form(**keys, **over))}{query}")
    assert res.status_code == 200, res.text
    return row_of(res.text, res.headers["content-security-policy"])


def draft_case(**over: Any) -> dict[str, Any]:
    """The row of the preview of edits that are not saved."""
    raw = {"name": "Inside", "design": {**DESIGN, "look": "bold"}, "privacy_contact": "a@b.test",
           "fields": [{"key": "f1", "label": "Your email", "type": "email", "required": True}],
           **over}
    page = form_preview.draft_page(raw, ORG_NAME, "n0nce")
    return row_of(page.decode(), form_page.page_csp("n0nce", (), script=False, preview=True))


def golden() -> dict[str, Any]:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))
