"""The pure rules of an org template that the store and the document draft
share (API-8a S3b, S3c and S4a, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.14. ``api_org_templates``
(the store and the connect plan) and ``api_document`` (the parse and the
converter of a document draft) both read these rules, so the two never
disagree. This module does no I/O and imports only the standard library, the
pure ``template`` module and ``acb_skills.hidden_text``. So the child process
of the draft (``api_document_child.py``) can load it without the gateway app.
It reads no environment (``test_api_no_env_credentials.py``).
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

from acb_skills.hidden_text import strip_hidden

from gateway.connections.api.template import MAX_TEXT, TEMPLATE_ID_PATTERN, Limits

#: The call limits of every org template (§2.14). The stored body holds no
#: limits. With no daily cap, the daily budget is ``call.DEFAULT_DAILY_BUDGET``.
ORG_TEMPLATE_LIMITS = Limits(per_minute=60, per_day=None)

#: The longest ``source_url``.
MAX_SOURCE_URL = 500

#: The one region of an org template. Its origin is ``https://`` plus the host.
REGION = "main"

#: The control characters of the text rule: Cc, the line and paragraph
#: separators, and a lone surrogate.
_CONTROL: frozenset[str] = frozenset({"Cc", "Zl", "Zp", "Cs"})

_ID = re.compile(TEMPLATE_ID_PATTERN)
_NOT_ID = re.compile(r"[^a-z0-9_]")
#: The host part of a document address: ASCII letters, digits, dots and
#: hyphens, with no user name and no port.
_NETLOC = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,252})")


def text_ok(value: object, most: int = MAX_TEXT) -> bool:
    """True for a text of at most *most* characters that equals
    ``strip_hidden(value)`` and holds no control character (§2.14)."""
    return (isinstance(value, str) and len(value) <= most and strip_hidden(value) == value
            and not any(unicodedata.category(ch) in _CONTROL for ch in value))


def template_id_of(service_id: object) -> str | None:
    """The template id of a ``service_id`` (§2.14): lower case, each
    character outside ``[a-z0-9_]`` changed to ``_``, cut to 32 characters.
    ``None`` when the result does not start with a letter."""
    if not isinstance(service_id, str) or not text_ok(service_id):
        return None
    candidate = _NOT_ID.sub("_", service_id.lower())[:32]
    return candidate if _ID.fullmatch(candidate) else None


def plain_https_url(value: object, most: int = MAX_SOURCE_URL) -> bool:
    """True for the address of a document: the ONE rule of ``source_url``
    and of the ``document_url`` of the draft route (§2.14, S3c and S4a).

    It starts with exactly ``https://`` (the CHECK of the column is a LIKE
    that sees case). It holds no space, no control character, no backslash,
    no user name, no port, no query and no fragment, and it is at most
    *most* characters. The host is ASCII letters, digits, dots and hyphens
    only, so an ``@`` in the authority (a user name) is refused. An ``@`` in
    the path, such as ``/npm/x@1.2/openapi.yaml``, is allowed. ``urlsplit``
    alone lower-cases the scheme and strips a leading space, so it is only
    the last check. A key in an address hides in a user name, a query or a
    fragment, so the rule refuses all three.
    """
    if (not isinstance(value, str) or not text_ok(value, most)
            or not value.startswith("https://") or not value.isprintable()
            or any(ch.isspace() for ch in value)
            or any(ch in value for ch in "\\?#")):
        return False
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return (parts.scheme == "https" and bool(parts.hostname) and not parts.query
            and not parts.fragment and _NETLOC.fullmatch(parts.netloc) is not None)


__all__ = [
    "MAX_SOURCE_URL",
    "ORG_TEMPLATE_LIMITS",
    "REGION",
    "plain_https_url",
    "template_id_of",
    "text_ok",
]
