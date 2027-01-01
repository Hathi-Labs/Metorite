"""A 422 of the Console is short (task 7070).

pydantic makes one error for each wrong item of a body, and FastAPI sends each one
back with the refused input in it.

:class:`ShortErrors` is the route class of the app. Above :data:`MOST_ERRORS` it gives
one error that says so, and builds no other. :func:`answer` drops each large input.

⚠️ ``_type_adapter`` is a private name of FastAPI. pydantic has no limit for errors, and
FastAPI has no public place between the two. The fence is
``tests/unit/test_customer_console_short_errors.py``. It walks the routes of the app, so
an upgrade that moves the name turns it red.
"""

from __future__ import annotations

import math
from typing import Any

from fastapi import Request
from fastapi.dependencies.models import Dependant
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import ValidationError
from pydantic_core import PydanticCustomError

#: The largest request model has fewer fields than this.
MOST_ERRORS = 50
#: The characters of a refused input, and of a key that the caller chose.
MOST_TEXT = 200
#: The characters of one message.
MOST_MESSAGE = 500


class _Bounded:
    """The type adapter of one body, with a limit on its errors."""

    def __init__(self, adapter: Any) -> None:
        self._adapter = adapter

    def __getattr__(self, name: str) -> Any:
        if name == "_adapter":  # A copy asks for it before it exists.
            raise AttributeError(name)
        return getattr(self._adapter, name)

    def validate_python(self, *args: Any, **kwargs: Any) -> Any:
        try:
            return self._adapter.validate_python(*args, **kwargs)
        except ValidationError as exc:
            if exc.error_count() <= MOST_ERRORS:
                raise
            title = exc.title
        many = PydanticCustomError(
            "too_many_errors", "The body has more than {most} errors", {"most": MOST_ERRORS}
        )
        raise ValidationError.from_exception_data(title, [{"type": many, "input": None}])


def _bound(dependant: Dependant) -> None:
    for field in dependant.body_params:
        if not isinstance(field._type_adapter, _Bounded):
            field._type_adapter = _Bounded(field._type_adapter)
    for part in dependant.dependencies:
        _bound(part)


class ShortErrors(APIRoute):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        _bound(self.dependant)


def _text(value: str | bytes, most: int = MOST_TEXT) -> str:
    """The start of a text that a caller chose, in a form that JSON always takes."""
    raw = value[:most]
    if isinstance(raw, str):
        # A lone surrogate is legal in JSON and has no UTF-8 form.
        raw = raw.encode("utf-8", "replace")
    # The cut can be inside a character.
    return raw.decode("utf-8", "replace")


def _short(error: dict[str, Any]) -> dict[str, Any]:
    """⚠️ The input of a missing field is the whole object around it."""
    kept = {**error, "loc": tuple(
        _text(part) if isinstance(part, str) else part for part in error.get("loc", ()))}
    # A check of ours can quote the value in its sentence.
    if "msg" in error:
        kept["msg"] = _text(str(error["msg"]), MOST_MESSAGE)
    if isinstance(kept.get("ctx"), dict):
        kept["ctx"] = {
            k: _text(v) if isinstance(v, (str, bytes)) else v for k, v in kept["ctx"].items()}
    refused = kept.get("input")
    if isinstance(refused, (str, bytes)):
        kept["input"] = _text(refused)
    elif isinstance(refused, float) and not math.isfinite(refused):
        kept["input"] = str(refused)
    elif isinstance(refused, int) and refused.bit_length() > 256:
        del kept["input"]  # A number can have thousands of digits.
    elif isinstance(refused, (dict, list)) and refused:
        del kept["input"]
    return kept


async def answer(_: Request, exc: RequestValidationError) -> JSONResponse:
    """The 422 of FastAPI, without the large inputs."""
    errors = [_short(error) for error in exc.errors()[:MOST_ERRORS]]
    return JSONResponse({"detail": jsonable_encoder(errors)}, status_code=422)
