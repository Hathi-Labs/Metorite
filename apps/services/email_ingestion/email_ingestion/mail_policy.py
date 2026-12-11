"""The policy that reads the mail of a stranger (task 6069).

The header parser of the standard library copies the rest of a header for each
word of it. A ``Subject`` of 1 MB took 23 s, and a ``Content-Type`` of 100 KB
took 4 s for each read of it. A real header is short: RFC 5322 §2.1.1 allows
998 characters on a line.

So :data:`MAIL_POLICY` is ``email.policy.default``, and it reads the first
:data:`HEADER_MAX_CHARS` characters of a header. A longer ``Subject`` ends with
the mark of a cut body, so a reader sees the cut. The address headers do not
come through here. :mod:`email_ingestion.addresses` reads them raw.

:data:`MAIL_COMPAT32` is ``email.policy.compat32`` with the same limit on the
``Content-`` headers. A parameter of one can name its own charset (RFC 2231),
and the library decodes it with any codec of Python, ``punycode`` too.

Fence: ``tests/unit/test_mail_text_linear.py``.
"""

from __future__ import annotations

from email.policy import Compat32, EmailPolicy
from typing import Any

from email_ingestion.persist import TRUNCATION_MARKER

#: The characters of one header that the parser reads.
HEADER_MAX_CHARS = 3_000


class _MailPolicy(EmailPolicy):
    def header_fetch_parse(self, name: str, value: Any) -> Any:
        if isinstance(value, str) and len(value) > HEADER_MAX_CHARS:
            value = value[:HEADER_MAX_CHARS]
            if name.lower() == "subject":
                value += TRUNCATION_MARKER
        return super().header_fetch_parse(name, value)


class _MailCompat32(Compat32):
    def header_fetch_parse(self, name: str, value: Any) -> Any:
        if isinstance(value, str) and name.lower().startswith("content-"):
            value = value[:HEADER_MAX_CHARS]
        return super().header_fetch_parse(name, value)


MAIL_POLICY = _MailPolicy()
MAIL_COMPAT32 = _MailCompat32()
