"""The grid of a workbook, a CSV or a TSV, and the slides of a deck, for the file viewer
(FV-1 task 5763, FV-2 task 5764).

ONE seam for the three routes that serve the bytes of a file to the viewer
(``?format=table`` and ``?format=slides``): the session workspace file, the artifacts file and the
email attachment. A route calls :func:`table_response` AFTER its own auth,
tenant and size checks, so the preview has the download's access, never more.
The parse is ``acb_skills.attachment_tools.table_bounded``: the same capped
reader, slot pool and deadline as the chat text.
"""
from __future__ import annotations

from acb_skills.attachment_tools import slides_bounded, table_bounded
from fastapi.responses import JSONResponse


#: The two sentences of ``attachment_tools._parse_text`` that mean "try again".
_RETRY = ("Another file is being read now", "Reading this file took too long")


def _refusal(got: str) -> JSONResponse:
    # A busy reader or a slow parse is not a refusal of the file: the
    # member can try again, so it is a 503 and not a 422 (review round 1).
    retry = got.startswith(_RETRY)
    return JSONResponse(status_code=503 if retry else 422, content={"detail": got})


async def slides_response(data: bytes, suffix: str) -> JSONResponse:
    """``{slides, total, stopped}`` as JSON for a deck (FV-2), or the refusal."""
    got = await slides_bounded(data, (suffix or "").lower())
    if isinstance(got, str):
        return _refusal(got)
    return JSONResponse(content={"slides": got.slides, "total": got.total, "stopped": got.stopped})


async def preview_response(fmt: str, data: bytes, suffix: str) -> JSONResponse:
    """The preview of *fmt* (``table`` or ``slides``) for the bytes of a file."""
    if fmt == "slides":
        return await slides_response(data, suffix)
    return await table_response(data, suffix)


async def table_response(data: bytes, suffix: str) -> JSONResponse:
    """``{sheets, stopped}`` as JSON, or a 422 whose ``detail`` is the one
    sentence of the reader, for a refusal the member can read."""
    got = await table_bounded(data, (suffix or "").lower())
    if isinstance(got, str):
        return _refusal(got)
    return JSONResponse(content={"sheets": got.sheets, "stopped": got.stopped})
