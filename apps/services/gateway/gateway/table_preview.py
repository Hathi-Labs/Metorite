"""The grid of a workbook, a CSV or a TSV, for the file viewer (FV-1, task 5763).

ONE seam for the three routes that serve the bytes of a file to the viewer
(``?format=table``): the session workspace file, the artifacts file and the
email attachment. A route calls :func:`table_response` AFTER its own auth,
tenant and size checks, so the preview has the download's access, never more.
The parse is ``acb_skills.attachment_tools.table_bounded``: the same capped
reader, slot pool and deadline as the chat text.
"""
from __future__ import annotations

from acb_skills.attachment_tools import table_bounded
from fastapi.responses import JSONResponse


#: The two sentences of ``attachment_tools._parse_text`` that mean "try again".
_RETRY = ("Another file is being read now", "Reading this file took too long")


async def table_response(data: bytes, suffix: str) -> JSONResponse:
    """``{sheets, stopped}`` as JSON, or a 422 whose ``detail`` is the one
    sentence of the reader, for a refusal the member can read."""
    got = await table_bounded(data, (suffix or "").lower())
    if isinstance(got, str):
        # A busy reader or a slow parse is not a refusal of the file: the
        # member can try again, so it is a 503 and not a 422 (review round 1).
        retry = got.startswith(_RETRY)
        return JSONResponse(status_code=503 if retry else 422, content={"detail": got})
    return JSONResponse(content={"sheets": got.sheets, "stopped": got.stopped})
