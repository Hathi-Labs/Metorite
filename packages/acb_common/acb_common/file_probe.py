"""The closed list of the files that an outside agent may attach to a task.

FORGE-W6 (``project-docs/specs/metorite_forge.md`` §11.7). An agent sends a
file that it made for a person through ``attach_task_file``. The list here is
the ONE list. The gateway decides by it (``routes/projects/attachments.py``),
and the agent edge asks it first, so a refused file costs no request.

Two checks, in this order:

1. The ending of the file name is on :data:`AGENT_FILE_TYPES`. The list holds
   no HTML, no SVG, no script and no program.
2. The first bytes agree with that ending, where the type has first bytes. A
   PDF, an Office file, a ZIP and an image have them. A text type has none, so
   there the check is that the bytes look like text.

It reads the first bytes only. It opens no archive, so a ZIP bomb costs
nothing here, and it decodes no pixel. An image takes its type from its bytes
(``image_probe.sniff_image_mime``), so a JPEG that is called ``x.png`` is
stored as a JPEG, as an upload of a member is.

The list binds an agent only. A member in the app keeps the rules of the
upload route.
"""
from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from acb_common.image_probe import RASTER_MIMES, sniff_image_mime

__all__ = ["AGENT_FILE_MIMES", "AGENT_FILE_TYPES", "agent_file_ending", "agent_file_type"]

_OOXML = "application/vnd.openxmlformats-officedocument."
_ODF = "application/vnd.oasis.opendocument."

#: Each ending that an agent may attach, with the type that Metorite stores.
AGENT_FILE_TYPES: Mapping[str, str] = MappingProxyType({
    "pdf": "application/pdf",
    "pptx": _OOXML + "presentationml.presentation",
    "ppt": "application/vnd.ms-powerpoint",
    "docx": _OOXML + "wordprocessingml.document",
    "doc": "application/msword",
    "xlsx": _OOXML + "spreadsheetml.sheet",
    "xls": "application/vnd.ms-excel",
    "csv": "text/csv",
    "tsv": "text/tab-separated-values",
    "md": "text/markdown",
    "txt": "text/plain",
    "json": "application/json",
    "zip": "application/zip",
    "odt": _ODF + "text",
    "ods": _ODF + "spreadsheet",
    "odp": _ODF + "presentation",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
})

#: Every type of the list. No other type leaves the edge in a file write.
AGENT_FILE_MIMES: frozenset[str] = frozenset(AGENT_FILE_TYPES.values()) | RASTER_MIMES

#: The first bytes of a type, by its ending. ``PK\x05\x06`` is an empty ZIP.
_ZIP = (b"PK\x03\x04", b"PK\x05\x06")
_OLE = (bytes.fromhex("d0cf11e0a1b11ae1"),)
_MAGIC: Mapping[str, tuple[bytes, ...]] = MappingProxyType({
    "pdf": (b"%PDF-",),
    **dict.fromkeys(("pptx", "docx", "xlsx", "zip", "odt", "ods", "odp"), _ZIP),
    **dict.fromkeys(("ppt", "doc", "xls"), _OLE),
})
_IMAGES = frozenset({"png", "jpg", "jpeg", "gif", "webp"})

#: How much of a text file the check reads, and the two byte order marks of
#: UTF-16, whose text holds a NUL byte.
_TEXT_HEAD_BYTES = 8192
_UTF16 = (b"\xff\xfe", b"\xfe\xff")


def agent_file_ending(name: str) -> str | None:
    """The ending of *name* in lower case when it is on the list, or ``None``.

    Only the LAST ending counts, so ``x.pdf.exe`` is an ``exe``. A name with
    no dot has no ending. A trailing space or dot is part of the ending, so it
    is not on the list."""
    head, dot, ending = name.rpartition(".")
    ending = ending.lower()
    return ending if head and dot and ending in AGENT_FILE_TYPES else None


def _is_text(data: bytes) -> bool:
    """True when the first bytes look like text: no NUL byte, or UTF-16."""
    head = bytes(data[:_TEXT_HEAD_BYTES])
    return head.startswith(_UTF16) or b"\x00" not in head


def agent_file_type(name: str, data: bytes) -> str | None:
    """The type to store for a file that an agent attaches, or ``None``.

    ``None`` is a refusal: the ending is not on the list, or the first bytes
    are the bytes of something else."""
    ending = agent_file_ending(name)
    if ending is None:
        return None
    if ending in _IMAGES:
        return sniff_image_mime(data)
    magic = _MAGIC.get(ending)
    if magic is not None:
        return AGENT_FILE_TYPES[ending] if bytes(data[:8]).startswith(magic) else None
    return AGENT_FILE_TYPES[ending] if _is_text(data) else None
