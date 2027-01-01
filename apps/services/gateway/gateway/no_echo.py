"""A route class whose refused body never comes back.

FastAPI puts the refused value in the ``input`` of a 422, and the name of an
extra key in its ``loc``. So the answer holds text that the caller typed. A
lone surrogate in that text is worse: the answer cannot be encoded, the route
answers 500, and uvicorn writes the traceback with the text into the log.

:class:`NoEchoRoute` keeps :data:`ERROR_KEYS` of each error, with no refused
value and no name of an extra key. ⚠️ **A key of a dict stays in ``loc``.** For
a body with a ``dict[str, ...]`` field, FastAPI puts the caller's key there, so
such a body must not hold private text in its keys. Three bodies have one:

* the box health report and ``POST /foreman/sync``, which extends it. Their
  ``leases`` and ``idle_counts`` hold the lease and idle kinds that a machine
  sends.
* ``POST /whatsapp/accounts``. Its ``credentials`` is a ``dict[str, Any]``. An
  ``Any`` value gives no error of its own, so its key does not come back. Do
  not give those values a stricter type.

Put it on a route whose body holds private text: ``route_class=`` of a
router, or ``route_class_override=`` of one ``add_api_route``.

Users: ``routes/box_health.py`` (FLEET-8), ``routes/foreman_sync.py``,
``routes/foreman_log.py`` (SRV-5a),
``routes/projects/guess.py`` (WS-64 PF-2) and each ``/whatsapp`` route (WS-20
WA-C4a). Fences: ``tests/unit/test_projects_guess_body.py``,
``tests/unit/test_wa_reauth_r8.py`` and
``tests/unit/test_agent_box_health_r8.py``.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException

#: The keys of an error that go back. The ``input`` and the ``ctx`` are left
#: out, because they hold the refused value.
ERROR_KEYS: tuple[str, ...] = ("type", "loc", "msg")

#: The detail of FastAPI's 400 for bytes that are no text, or JSON that is too
#: deep. It is a body error too, so it becomes the 422 of a body with no JSON.
_UNREADABLE = "There was an error parsing the body"


def _quiet(error: Any) -> dict[str, Any]:
    kept = {key: error[key] for key in ERROR_KEYS if key in error}
    if kept.get("type") == "extra_forbidden":
        kept["loc"] = tuple(kept["loc"])[:-1]  # the last part is the caller's own key
    return kept


class NoEchoRoute(APIRoute):
    """A route that answers 422 for each body error, with no value of the body.
    The body stays a typed model, so the docs still read its fields."""

    def get_route_handler(self) -> Any:
        handler = super().get_route_handler()

        async def run(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                raise RequestValidationError([_quiet(e) for e in exc.errors()]) from None
            except HTTPException as exc:
                if exc.status_code == 400 and exc.detail == _UNREADABLE:
                    raise RequestValidationError([{
                        "type": "json_invalid", "loc": ("body",),
                        "msg": "The body is not JSON."}]) from None
                raise

        return run


__all__ = ["ERROR_KEYS", "NoEchoRoute"]
