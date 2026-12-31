"""The grid of a workbook, a CSV or a TSV, and the slides of a deck, for the file viewer
(FV-1 task 5763, FV-2 task 5764).

ONE seam for the three routes that serve the bytes of a file to the viewer
(``?format=table`` and ``?format=slides``): the session workspace file, the artifacts file and the
email attachment. A route calls :func:`table_response` AFTER its own auth,
tenant and size checks, so the preview has the download's access, never more.
The parse is ``acb_skills.attachment_tools.table_bounded``: the same capped
reader, slot pool and deadline as the chat text.

``chat`` marks a file of a chat workspace, which holds up to 50 MB (task 7362).
Above 25 MB it reads on the large path. Mail and task files keep their cap.
"""
from __future__ import annotations

from acb_skills.attachment_text import (
    TEXT_PREVIEW_SUFFIXES,
    ReaderBusy,
    unsupported_sentence,
)
from acb_skills.attachment_tools import (
    chat_text_bounded,
    parse_bounded,
    slides_bounded,
    table_bounded,
)
from fastapi.responses import JSONResponse

#: The two sentences of ``attachment_tools._parse_text`` that mean "try again".
_RETRY = ("Another file is being read now", "Reading this file took too long")


def _refusal(got: str) -> JSONResponse:
    # A busy reader or a slow parse is not a refusal of the file: the
    # member can try again, so it is a 503 and not a 422 (review round 1).
    retry = isinstance(got, ReaderBusy) or got.startswith(_RETRY)
    return JSONResponse(status_code=503 if retry else 422, content={"detail": got})


async def slides_response(data: bytes, suffix: str, *, chat: bool = False) -> JSONResponse:
    """``{slides, total, stopped}`` as JSON for a deck (FV-2), or the refusal."""
    got = await slides_bounded(data, (suffix or "").lower(), chat=chat)
    if isinstance(got, str):
        return _refusal(got)
    return JSONResponse(content={"slides": got.slides, "total": got.total, "stopped": got.stopped})


async def text_response(data: bytes, suffix: str, *, chat: bool = False) -> JSONResponse:
    """``{text, stopped}`` for an OpenDocument text file, or an older Office
    file (task 6040), or the refusal (FV-4).

    Any other kind gets the 422 and the sentence of ``unsupported_sentence``, so
    the viewer shows a sentence and a Download button, never hex.
    """
    kind = (suffix or "").lower()
    if kind not in TEXT_PREVIEW_SUFFIXES:
        return JSONResponse(status_code=422, content={"detail": unsupported_sentence(kind)})
    got = await (chat_text_bounded(data, kind) if chat
                 else parse_bounded(data, kind, ocr=False))
    if isinstance(got, str):
        return _refusal(got)
    return JSONResponse(content={"text": got.text, "stopped": got.stopped})


async def preview_response(
    fmt: str, data: bytes, suffix: str, *, chat: bool = False,
) -> JSONResponse:
    """The preview of *fmt* (``table``, ``slides`` or ``text``) for the bytes of a file."""
    if fmt == "text":
        return await text_response(data, suffix, chat=chat)
    if fmt == "slides":
        return await slides_response(data, suffix, chat=chat)
    return await table_response(data, suffix, chat=chat)


async def table_response(data: bytes, suffix: str, *, chat: bool = False) -> JSONResponse:
    """``{sheets, stopped}`` as JSON, or a 422 whose ``detail`` is the one
    sentence of the reader, for a refusal the member can read."""
    got = await table_bounded(data, (suffix or "").lower(), chat=chat)
    if isinstance(got, str):
        return _refusal(got)
    return JSONResponse(content={"sheets": got.sheets, "stopped": got.stopped})
