"""A route class whose 422 never sends a refused value back (FLEET-8).

FastAPI puts the refused ``input`` in each error of a 422. A body can hold a
token, an account or a note, so a router that takes one uses this class. The
body stays a typed model, so the docs still read its fields.
``hide_input_in_errors`` of pydantic does not help: it hides the input in the
text of the exception only, and FastAPI builds its answer from ``errors()``.

Users: the box health writes, the foreman sync, and each ``/whatsapp`` route
(WS-20 WA-C4a). Fence: ``wa-reauth-422`` in
``tests/unit/test_wa_reauth_r8.py``.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute

#: The keys of an error item that the answer keeps. ``input`` holds the
#: refused value, and ``ctx`` can hold a part of it.
ERROR_KEYS: tuple[str, ...] = ("type", "loc", "msg")


class NoEchoRoute(APIRoute):
    """A 422 of this route keeps :data:`ERROR_KEYS` only."""

    def get_route_handler(self) -> Any:
        handler = super().get_route_handler()

        async def run(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                raise RequestValidationError([
                    {key: error[key] for key in ERROR_KEYS if key in error}
                    for error in exc.errors()]) from None

        return run
