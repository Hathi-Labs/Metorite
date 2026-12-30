"""The path of a gateway call that a chat tool makes (the ONE seam).

A tool builds its path from fixed words and from ids:

* :func:`gateway_path` takes one plain route path. Each tool client calls it at
  the one place where it joins the gateway address and the path.
* :func:`path_id` takes one id and gives it back as one segment of a path.

For any other value, both raise
:class:`~acb_common.tool_refusals.GatewayRefusal`. Fence:
``tests/unit/test_gateway_path.py``.
"""

from __future__ import annotations

import re
from typing import Any

from acb_common.tool_refusals import GatewayRefusal

#: One id: a UUID, a number, a slug, an address or a provider id. It starts
#: with a letter, a digit or ``_``.
_ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:@=+~-]{0,199}")

#: A dot in its URL form.
_DOT = re.compile(r"%(?:25)*2e", re.IGNORECASE)


def path_id(value: Any, what: str = "id") -> str:
    """*value* as one path segment, or a refusal that the model can read."""
    text = str(value if value is not None else "").strip()
    if _ID.fullmatch(text) is None:
        raise GatewayRefusal(
            f"{what} is not an id from an earlier tool result. Nothing was changed.")
    return text


def gateway_path(path: str) -> str:
    """*path* unchanged, or a refusal when it is not one plain route path."""
    text = str(path or "")
    route = text.split("?", 1)[0]
    if (
        not route.startswith("/")
        or "#" in text
        or "\\" in route
        or any(ord(c) < 32 or 127 <= ord(c) < 160 for c in text)
        or any(part in ("", ".", "..")
               for part in _DOT.sub(".", route[1:].removesuffix("/")).split("/"))
    ):
        raise GatewayRefusal(
            "The id of this call is not an id from an earlier tool result. "
            "Nothing was changed.")
    return text
