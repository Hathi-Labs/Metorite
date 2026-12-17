"""The sender check of a mailed invite (WS-CAL CE-16i item 1).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 rule 8. A
sender can forge a From line. The receiving mail service checks SPF, DKIM and
DMARC and writes its result in an ``Authentication-Results`` header (RFC 8601)
at the top of the mail. :func:`verdict` reads that header and gives one word
for the From domain of the stored mail:

* ``pass``: DMARC passed for the From domain, or (with no DMARC result) DKIM or
  SPF passed for a domain that aligns with it.
* ``fail``: no aligned pass, and one of these is true. DMARC, DKIM, SPF or
  Microsoft ``compauth`` says fail, softfail or permerror. Or a check passed
  for ANOTHER domain: a forger signs and sends with a domain of their own.
  The writer then treats the invite as a stranger's.
* ``none``: no header, or only results that are neither a pass nor a fail,
  such as ``none``, ``neutral`` or ``temperror``. Mail inside one organization
  often has no check. The writer keeps its other rules for it.

**The parse.** Quoted strings and comments (nested too) go first, because a
receiver can echo text of the sender in them. A DMARC fail wins over a DMARC
pass.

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
_RESULT = re.compile(r"^\s*(dmarc|dkim|spf|compauth)\s*=\s*([a-z]+)", re.IGNORECASE)
_PROP = re.compile(r"\b(header\.from|header\.d|header\.i|smtp\.mailfrom)\s*=\s*([^\s;()]+)",
                   re.IGNORECASE)
_COMMENT = re.compile(r"\([^()]*\)")
#: A quoted string with its quoted pairs (RFC 5322), closed.
_QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')
#: A quoted pair outside a quoted string, inside a comment.
_PAIR = re.compile(r"\\.")
#: Google signs the mail of a Workspace with no key of its own with this
#: domain: the From domain with "-" for ".", a date, then ``gappssmtp.com``.
#: Not verified: that Google signs with it only for mail of that domain. The
#: map is not one to one ("a.co.in" and "a-co.in" both give "a-co-in"), so a
#: twin domain with no DMARC record on the victim can pass (spec section 8.4).
_GAPPS = re.compile(r"^([a-z0-9-]+)\.\d+\.gappssmtp\.com$")


def _clean(results: str) -> str | None:
    """The header with no quoted string and no comment, nested or not. None
    when a quote or a comment has no end: the parse then fails closed."""
    text = results[:HEADER_MAX]
    parts: list[str] = []
    pos = 0
    while (quote := text.find('"', pos)) >= 0:
        # A quote with no end ends the parse. The pattern looked for the end
        # again from each quote after it (task 6069).
        if (found := _QUOTED.match(text, quote)) is None:
            return None
        parts.append(text[pos:quote])
        pos = found.end()
    text = _PAIR.sub("", " q ".join([*parts, text[pos:]]))
    for _ in range(50):
        cut = _COMMENT.sub(" ", text)
        if cut == text:
            break
        text = cut
    if "(" in text or ")" in text:
        return None
    return text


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


def _gapps(domain: str | None, sender: str) -> bool:
    """True for the DKIM domain that Google uses for a Workspace of *sender*."""
    found = _GAPPS.match(domain or "")
    return found is not None and found.group(1) == sender.replace(".", "-")


def verdict(results: str | None, from_email: str | None) -> str:
    """The word for the first ``Authentication-Results`` header *results* and
    the stored From address *from_email*."""
    sender = _domain(from_email)
    if not results or not sender:
        return NONE
    text = _clean(results)
    if text is None:
        return FAIL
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
    if any(r in _FAILS for r, _ in dmarc):
        return FAIL
    for result, props in dmarc:
        if result == "pass" and _aligned(_domain(props.get("header.from")) or sender, sender):
            return PASS
    if any(m == "compauth" and r in _FAILS for m, r, _ in found):
        return FAIL
    for method, result, props in found:
        if result != "pass":
            continue
        signer = _domain(props.get("header.d") or props.get("header.i"))
        if method == "dkim" and (_aligned(signer, sender) or _gapps(signer, sender)):
            return PASS
        if method == "spf" and _aligned(_domain(props.get("smtp.mailfrom")), sender):
            return PASS
    # No aligned pass. A fail, or a pass for another domain, is a forgery.
    if any(r in _FAILS or (r == "pass" and m in ("dkim", "spf", "dmarc"))
           for m, r, _ in found):
        return FAIL
    return NONE


def first_header(values: list[str] | tuple[str, ...] | None) -> str | None:
    """The first ``Authentication-Results`` value of a list in mail order."""
    for value in values or ():
        if value and value.strip():
            return value[:HEADER_MAX]
    return None
