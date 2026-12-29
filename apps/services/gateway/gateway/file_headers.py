"""The headers of a file that a route sends as it is (task 7262).

A member, a sender or a model wrote the file, and the browser gets it from our
own origin through the web proxy. HTML, SVG and XML run as a page when a member
opens the address in a tab. So the answer carries ``nosniff`` for each type, and
the ``sandbox`` policy for a type that a browser runs. The page still shows, and
it has no access to our origin. A PDF gets no sandbox, because the PDF viewer of
Chrome does not open in one.

The web proxy applies the same rule to each answer that it passes on
(``workbench/control_plane/src/lib/fileHeaders.ts``). This module is the second
lock. Never add ``allow-same-origin``: with ``allow-scripts`` it ends the sandbox.

Fence: ``tests/unit/test_file_headers.py``.
"""

from __future__ import annotations

import re

from gateway.pdf_render import attachment_disposition

FILE_SANDBOX = "sandbox allow-scripts allow-forms"

_TOKEN = r"[a-z0-9!#$&^_.+-]+"
_ONE_TYPE = re.compile(rf"\s*({_TOKEN}/{_TOKEN})\s*(?:;[^,]*)?", re.IGNORECASE | re.ASCII)
_RUNS = re.compile(
    r"text/(?:html|xml|xsl)|application/(?:xml|xslt|xhtml)|multipart/.*"
    r"|.*\+xml|.*svg.*|.*html.*")


def one_type(value: str | None) -> str | None:
    """The one clean type of a ``Content-Type``, lower case, else ``None``. A
    browser takes the last type of ``image/png, text/html``, so a list is no
    clean type."""
    found = _ONE_TYPE.fullmatch(value or "")
    return found.group(1).lower() if found else None


def may_run(value: str | None) -> bool:
    """True when a browser can run a body of this type as a page, or when the
    value is not one clean type."""
    base = one_type(value)
    return base is None or _RUNS.fullmatch(base) is not None


def type_guard(media_type: str | None) -> dict[str, str]:
    """``nosniff``, and the sandbox policy for a type that a browser runs. A
    route that writes its own ``Content-Disposition`` adds these."""
    headers = {"X-Content-Type-Options": "nosniff"}
    if may_run(media_type):
        headers["Content-Security-Policy"] = FILE_SANDBOX
    return headers


def file_headers(media_type: str | None, name: str) -> dict[str, str]:
    """The headers of the file *name*, which the browser may show."""
    return {
        "Content-Disposition": attachment_disposition(name, inline=True),
        **type_guard(media_type),
    }
