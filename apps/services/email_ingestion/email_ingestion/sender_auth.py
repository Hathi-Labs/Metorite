"""The sender check of a mailed invite (WS-CAL CE-16i item 1).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 rule 8. A
sender can forge a From line. The receiving mail service checks SPF, DKIM and
DMARC and writes its result in an ``Authentication-Results`` header (RFC 8601)
at the top of the mail. :func:`verdict` reads that header and gives one word
for the From domain of the stored mail:

* ``pass``: DMARC passed for the From domain, or (with no DMARC result) DKIM or
  SPF passed for a domain that aligns with it.
* ``fail``: no aligned pass, and DMARC, DKIM or SPF says fail, softfail or
  permerror. The writer then treats the invite as a stranger's.
* ``none``: no header, or only results such as ``none``, ``neutral`` or
  ``temperror``. Mail inside one organization often has no check. The writer
  keeps its other rules for it.

**Which header.** Only the FIRST ``Authentication-Results`` header counts. The
receiving service adds its header above each header that the mail already
held, so a header that the sender wrote is never the first one.

**The log** holds the word only. Never an address or a domain.

Fence: ``tests/unit/test_calendar_invite_sender_auth.py``.
"""
from __future__ import annotations

import re

PASS, FAIL, NONE = "pass", "fail", "none"
WORDS = frozenset({PASS, FAIL, NONE})

#: A header longer than this is cut. The results of one service are short.
HEADER_MAX = 8192

_FAILS = frozenset({"fail", "softfail", "permerror", "hardfail"})
_RESULT = re.compile(r"^\s*(dmarc|dkim|spf)\s*=\s*([a-z]+)", re.IGNORECASE)
_PROP = re.compile(r"\b(header\.from|header\.d|header\.i|smtp\.mailfrom)\s*=\s*([^\s;()]+)",
                   re.IGNORECASE)
_COMMENT = re.compile(r"\([^()]*\)")


def _domain(value: str | None) -> str | None:
    text = (value or "").strip().strip("<>\"'").lower().rstrip(".")
    if "@" in text:
        text = text.rsplit("@", 1)[1]
    return text or None


def _aligned(domain: str | None, sender: str) -> bool:
    """Relaxed alignment: the same domain, or one is a subdomain of the other."""
    if not domain:
        return False
    return domain == sender or domain.endswith("." + sender) or sender.endswith("." + domain)


def verdict(results: str | None, from_email: str | None) -> str:
    """The word for the first ``Authentication-Results`` header *results* and
    the stored From address *from_email*."""
    sender = _domain(from_email)
    if not results or not sender:
        return NONE
    text = _COMMENT.sub(" ", results[:HEADER_MAX])
    # The first part is the id of the service that checked the mail. Microsoft
    # 365 writes no id, so its first part is a result. Each part that is not a
    # result is skipped.
    found: list[tuple[str, str, dict[str, str]]] = []
    for part in text.split(";"):
        match = _RESULT.match(part)
        if not match:
            continue
        props = {k.lower(): v for k, v in _PROP.findall(part)}
        found.append((match.group(1).lower(), match.group(2).lower(), props))
    if not found:
        return NONE
    dmarc = [(r, p) for m, r, p in found if m == "dmarc"]
    for result, props in dmarc:
        if result == "pass" and _aligned(_domain(props.get("header.from")) or sender, sender):
            return PASS
    if any(r in _FAILS for r, _ in dmarc):
        return FAIL
    for method, result, props in found:
        if result != "pass":
            continue
        if method == "dkim" and _aligned(
                _domain(props.get("header.d") or props.get("header.i")), sender):
            return PASS
        if method == "spf" and _aligned(_domain(props.get("smtp.mailfrom")), sender):
            return PASS
    if any(r in _FAILS for _, r, _ in found):
        return FAIL
    return NONE


def first_header(values: list[str] | tuple[str, ...] | None) -> str | None:
    """The first ``Authentication-Results`` value of a list in mail order."""
    for value in values or ():
        if value and value.strip():
            return value[:HEADER_MAX]
    return None
