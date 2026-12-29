"""The body of a request, read by hand under a cap (TC-2b, task 6043).

Spec: ``project-docs/specs/team_chats.md`` §5 and §7.2 item 5.

FastAPI parses a declared file or body before any dependency runs. So the
routes declare none. They call :func:`read_form` for an upload and
:func:`read_json` for the rest, after the flag and the right.
It reads at most :data:`MAX_BODY_BYTES`. The multipart parser sees a body only
when the whole body is under the cap. Nothing goes to disk, because a group
chat is private: the parser spools in memory only.

The fields come in the body and never in the URL. A URL reaches the access
log, and a title, an email and the words of a search must not.

The shape is the one of ``routes/chat_transcribe.py``.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException, Request
from gateway.routes.team_chats.core import refuse
from starlette.datastructures import Headers, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

#: The largest file. The parser takes 25 MiB of text, and a zip of that text
#: is smaller. A zip that holds the media is larger, and the refusal says so.
MAX_FILE_BYTES = 30 * 1024 * 1024
#: The other parts: the title, the readers and the headers of each part.
FRAMING_BYTES = 512 * 1024
MAX_BODY_BYTES = MAX_FILE_BYTES + FRAMING_BYTES
#: The most text fields of one form. Each reader is one field.
MAX_FIELDS = 520
#: The longest text field, in bytes.
MAX_FIELD_BYTES = 4 * 1024
_CHUNK = 256 * 1024


@dataclass(frozen=True)
class UploadForm:
    """The file and the text fields. The ``repr`` hides both."""

    file: bytes = field(repr=False)
    fields: dict[str, list[str]] = field(repr=False)

    def one(self, name: str) -> str | None:
        """The first value of *name*, with no outer space. None when the form
        holds none, or an empty one."""
        for value in self.fields.get(name, ()):
            if value.strip():
                return value.strip()
        return None

    def every(self, name: str) -> list[str]:
        """Each value of *name*."""
        return list(self.fields.get(name, ()))


class _InMemoryParser(MultiPartParser):
    """The parser of Starlette, with a spool that never goes to disk."""

    spool_max_size = MAX_BODY_BYTES + 1


def too_large() -> HTTPException:
    return refuse(413, "too_large", "The file is too large. Export the group without media.")


def _bad_form() -> HTTPException:
    return refuse(400, "bad_form", "The upload did not arrive. Try again.")


async def read_capped(request: Request, limit: int, refusal: HTTPException) -> bytearray:
    """The raw body, or *refusal* past *limit*. It stops the read there."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise refusal
    buf = bytearray()
    async for chunk in request.stream():
        buf.extend(chunk)
        if len(buf) > limit:
            raise refusal
    return buf


async def read_json(request: Request, limit: int) -> Any:
    """The JSON body, or None for a body that is no JSON. 413 past *limit*."""
    raw = await read_capped(
        request, limit, refuse(413, "too_large", "The request is too large."))
    try:
        return json.loads(bytes(raw))
    except (ValueError, RecursionError):
        return None


async def read_form(request: Request, *, max_file: int = MAX_FILE_BYTES,
                    over: Callable[[], HTTPException] = too_large) -> UploadForm:
    """The one file and the fields of a multipart body. Raises *over* for a
    file of more than *max_file* bytes, 400 ``bad_form`` and 422 ``no_file``.
    *max_file* is :data:`MAX_FILE_BYTES` at most."""
    content_type = request.headers.get("content-type") or ""
    if not content_type.lower().startswith("multipart/form-data"):
        raise _bad_form()
    raw = await read_capped(request, max_file + FRAMING_BYTES, over())

    async def chunks() -> AsyncIterator[bytes]:
        for start in range(0, len(raw), _CHUNK):
            yield bytes(raw[start:start + _CHUNK])

    parser = _InMemoryParser(
        Headers({"content-type": content_type}), chunks(), max_files=1,
        max_fields=MAX_FIELDS, max_part_size=MAX_FIELD_BYTES)
    try:
        form = await parser.parse()
    except MultiPartException:
        raise _bad_form() from None
    try:
        part = form.get("file")
        data = await part.read() if isinstance(part, UploadFile) else b""
        fields: dict[str, list[str]] = {}
        for name, value in form.multi_items():
            if isinstance(value, str):
                fields.setdefault(name, []).append(value)
    finally:
        await form.close()
    if len(data) > max_file:
        raise over()
    if not data:
        raise refuse(422, "no_file", "Choose the file of the group.")
    return UploadForm(data, fields)
