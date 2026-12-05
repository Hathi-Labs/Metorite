"""CRM · the consent wording of a web form (CRM-FORMS S4, task 1439).

Spec: ``project-docs/specs/crm_conversational.md`` "S4 build notes" and
CRM-M11 "Consent wording v1" (D175.4).

This module is the ONE home of the wording. It holds each version word for
word, with its note. Version ``v1`` carries the note "Not read by a lawyer".
A lawyer reads v1 before the first real submission (D175.4). A visitor never
sees the note. A member gets it in ``consent_wording`` on the ``Form``
object (:func:`wording_out`).

**The texts.** ``{org}`` is the ``display_name`` of the organization of the
door. ``{contact}`` is ``privacy_contact`` of the form. :func:`render` fills
both in one pass, never ``str.format``, so a brace in a name is text. The
page escapes each value (``form_page.esc``).

**The version of a page.** :func:`render` gives ``notice_version``:
``<version>:<short hash>`` of the rendered notice and box. The page sends it
back in ``consent.notice_version``. A post whose value does not match the
texts now gets 422 ``reload`` and writes nothing. The server never stores a
text or a version from the client. It stores its own (B3).

**The box.** :func:`box_shows` is true only when ``show_marketing_box`` is
on and the form has a field of type ``email``. :data:`BOX_NAME` is the input
name of the box. It has a ``-``, so no field key can take it.

**A tick is a record, not a permission to send** (B7). ``confirmed_at``
stays NULL. No send path may read a NULL ``confirmed_at`` as a permission.

The one SQL here is the read of the org name. Only
``routes/crm/public_form.py`` writes ``crm_consents``. Fences:
``tests/unit/test_crm_consent.py`` and ``tests/unit/test_crm_consent_r8.py``.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from gateway import form_targets
from sqlalchemy import text

#: The purposes of a consent row (the CHECK ``crm_consents_purpose``).
ENQUIRY_NOTICE = "enquiry_notice"
MARKETING_EMAIL = "marketing_email"
PURPOSES: tuple[str, ...] = (ENQUIRY_NOTICE, MARKETING_EMAIL)

#: The input name of the marketing box. A field key has no ``-``.
BOX_NAME = "x-mk-n"

#: The one email check of a form: an answer of a field of type ``email``,
#: and ``privacy_contact`` (B4).
EMAIL_RE = re.compile(r"\A[^@\s]{1,64}@[^@\s]{1,253}\.[^@\s.]{2,63}\Z")


def is_email(value: str | None) -> bool:
    """True for one email address of at most 254 letters."""
    value = (value or "").strip()
    return len(value) <= 254 and bool(EMAIL_RE.match(value))


@dataclass(frozen=True)
class Wording:
    """One version of the wording, word for word."""

    version: str
    notice: str
    box: str
    note: str


#: Each version of the wording. Never change a text in place: add a version.
WORDINGS: dict[str, Wording] = {
    "v1": Wording(
        version="v1",
        notice=("{org} uses your name, email and phone to answer this request. "
                "We keep them in our customer records. To see, correct or delete them, "
                "write to {contact}. You can also complain to the Data Protection Board "
                "of India."),
        box=("Send me news and offers from {org} by email. I can stop them at any "
             "time with the link in each email."),
        note="Not read by a lawyer",
    ),
}

#: The version that a page shows now.
CURRENT = "v1"


def wording_hash(version: str) -> str:
    """The SHA-256 of the templates of one version. A test pins each one, so a
    change of a word in place fails."""
    w = WORDINGS[version]
    raw = "\n".join((w.version, w.notice, w.box, w.note)).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class Rendered:
    """The texts of one page, and the version that the page sends back."""

    version: str
    notice: str
    box: str
    notice_version: str


_SLOT_RE = re.compile(r"\{(org|contact)\}")


def _fill(template: str, org: str, contact: str) -> str:
    """One pass over the template, so a ``{contact}`` inside the org name
    stays text."""
    values = {"org": org, "contact": contact}
    return _SLOT_RE.sub(lambda m: values[m.group(1)], template)


def render(org: str, contact: str, version: str = CURRENT) -> Rendered:
    """The notice and the box for *org* and *contact*, and their version."""
    w = WORDINGS[version]
    org = (org or "").strip()
    contact = (contact or "").strip()
    notice = _fill(w.notice, org, contact)
    box = _fill(w.box, org, contact)
    digest = hashlib.sha256(f"{notice}\x00{box}".encode()).hexdigest()[:16]
    return Rendered(version=w.version, notice=notice, box=box,
                    notice_version=f"{w.version}:{digest}")


def has_email_field(fields: Sequence[Mapping[str, Any]]) -> bool:
    """True when a field of the form has the type ``email``."""
    return any(form_targets.form_type(str(f.get("type") or "")) == "email" for f in fields)


def box_shows(fields: Sequence[Mapping[str, Any]], show_marketing_box: Any) -> bool:
    """True when the page shows the marketing box (B5)."""
    return bool(show_marketing_box) and has_email_field(fields)


def first_answer(fields: Sequence[Mapping[str, Any]], answers: Mapping[str, Any],
                 kind: str) -> str | None:
    """The answer of the first field of *kind* that has one, in form order.
    The answers are checked values (``public_form.check_values``)."""
    for field in fields:
        if form_targets.form_type(str(field.get("type") or "")) != kind:
            continue
        value = answers.get(str(field.get("key") or ""))
        if isinstance(value, str) and value:
            return value
    return None


def wording_out(org: str, contact: str | None) -> dict[str, Any]:
    """``consent_wording`` of the ``Form`` object, for members only. The note
    shows here and never on the page. ``notice`` is null while the form has
    no contact, because the page then shows no form (B4)."""
    w = WORDINGS[CURRENT]
    contact = (contact or "").strip()
    rendered = render(org, contact or "")
    return {
        "version": w.version,
        "note": w.note,
        "notice": rendered.notice if contact else None,
        "box": rendered.box,
    }


_ORG_NAME_SQL = "SELECT display_name FROM organization WHERE id = CAST(:o AS uuid)"


async def org_name(db: Any, org: str) -> str:
    """The ``display_name`` of *org*, the ``{org}`` of the wording."""
    value = (await db.execute(text(_ORG_NAME_SQL), {"o": org})).scalar_one_or_none()
    return str(value or "").strip()


__all__ = [
    "BOX_NAME",
    "CURRENT",
    "EMAIL_RE",
    "ENQUIRY_NOTICE",
    "MARKETING_EMAIL",
    "PURPOSES",
    "WORDINGS",
    "Rendered",
    "Wording",
    "box_shows",
    "first_answer",
    "has_email_field",
    "is_email",
    "org_name",
    "render",
    "wording_hash",
    "wording_out",
]
