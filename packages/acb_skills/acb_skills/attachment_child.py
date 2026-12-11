"""The text readers of an attachment, in a confined child process (task 6072).

The gateway is ONE process for all organizations. A reader of
:mod:`acb_skills.attachment_text` had a time limit in it and no memory limit:
a hostile PDF of 180 KB took 447 MB. So no reader runs in the gateway process.
:func:`extract_text`, :func:`extract_table` and :func:`extract_slides` have the
names and the answers of the readers. Each call starts one child,
``attachment_text_worker.py``, for one file, and the child ends with it.

**Two callers.** :mod:`acb_skills.attachment_tools` calls these on its own
thread pool, under the slots of ``MAX_PARSES``. ``gateway.kb_sync.index`` calls
:func:`extract_text` in a worker thread, one at a time. Each call blocks, so
never call one on the event loop.

**The child** is the mechanism of :mod:`acb_skills.attachment_ocr`
(``_run_blocking``) and of :mod:`acb_skills.child_confine`. There is no second
one. It gets no secret, at most :data:`MEMORY_BYTES` of address space and
:data:`CPU_SECONDS` of CPU time, and a kill at the deadline. The kernel ends it
first when memory is short. Landlock and seccomp close the files and the
network. On Linux with no Landlock it reads nothing (``unavailable``). On
another system, a dev box, it runs with no confinement, and the log says so.

**The answer is not trusted.** The child read a hostile file, so :class:`_Answer`
checks each line, and at most :data:`MAX_ANSWER_BYTES` of it.

Fence: ``tests/unit/test_attachment_child.py``.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from acb_common import get_logger

from acb_skills import attachment_ocr, attachment_text
from acb_skills.attachment_text import (
    _CONTROLS,
    KIND_NAMES,
    LEGACY_OFFICE,
    MAX_EXTRACT_CHARS,
    MAX_FILE_BYTES,
    SUPPORTED_SUFFIXES,
    AttachmentRefused,
    Extracted,
    FontsRefused,
    Slides,
    Table,
    too_large_sentence,
    unsupported_sentence,
)

__all__ = ["ReaderUnavailable", "extract_slides", "extract_table", "extract_text"]

_log = get_logger("acb_skills.attachment_child")

#: The address space of one child on Linux. Python and pypdf take 110 MB of it.
MEMORY_BYTES = 512 * 1024 * 1024
#: The CPU seconds of one child on Linux. The kill at the deadline comes first.
CPU_SECONDS = 30
#: A read that has not answered this long after its deadline is killed.
KILL_MARGIN_S = 1.5
#: The bytes of one answer. A text is at most 8 MB of them.
MAX_ANSWER_BYTES = 16 * 1024 * 1024
#: The lines of one answer: 50 sheets of 1,000 rows, or the pieces of a text.
MAX_ANSWER_LINES = 60_000
#: Landlock for the file system. Seccomp closes the network with no Landlock rule.
LANDLOCK_ABI = 1
_MAX_SENTENCE = 600

_WORKER = Path(__file__).resolve().with_name("attachment_text_worker.py")

_OTHER_COPY = "Attach a shorter file, or a copy of it as plain text."
_MEMORY = f"Reading this file needs too much memory, so I stopped. {_OTHER_COPY}"
_CRASHED = (
    "The reader stopped before the end of this file, so I have no text of it. "
    "Try again. If it stops again, attach a copy as plain text or as a new PDF."
)
_TOO_BIG = (
    "This file is too large to show here. Download it, or attach a smaller part of it."
)
_UNAVAILABLE = (
    "I cannot read files just now, because the file reader did not start. Try again "
    "in a few minutes. If it still does not start, tell the support team of Metorite."
)


class ReaderUnavailable(RuntimeError):
    """No child started, or it could not confine itself. This says nothing about
    the file, so no caller may keep it as an answer about the file."""


class _NoSlot:
    """``attachment_ocr._run_blocking`` gives a slot back. The caller has it here."""

    def release(self) -> None:
        return


class _Answer:
    """The lines of one child, checked as they arrive."""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._size = 0
        self.lines: list[tuple[str, Any]] = []
        self.refused: AttachmentRefused | None = None
        self.fault: str | None = None
        self.ended = False
        self.bad = False
        self.flooded = False
        self.timed_out = False

    def feed(self, chunk: bytes) -> bool:
        """Take *chunk*. ``False`` ends the child."""
        self._size += len(chunk)
        if self._size > MAX_ANSWER_BYTES or len(self.lines) > MAX_ANSWER_LINES:
            self.flooded = True
            return False
        start = len(self._buffer)
        self._buffer += chunk
        while not self.bad and (cut := self._buffer.find(b"\n", start)) >= 0:
            line = bytes(self._buffer[:cut])
            del self._buffer[: cut + 1]
            start = 0
            self._line(line)
        return not self.bad

    def _line(self, raw: bytes) -> None:
        try:
            item = json.loads(raw.decode("utf-8", "surrogatepass"))
        except (ValueError, RecursionError):
            item = None
        if not isinstance(item, dict) or not item or self.ended:
            self.bad = True
        elif "refused" in item:
            said = item["refused"]
            if not isinstance(said, str) or len(said) > _MAX_SENTENCE or not said.isprintable():
                self.bad = True
            else:
                kind = FontsRefused if item.get("fonts") is True else AttachmentRefused
                self.refused, self.ended = kind(said), True
        elif "fault" in item:
            self.fault, self.ended = str(item["fault"])[:20], True
        elif "end" in item:
            self.ended = True
        else:
            (name, value), *more = item.items()
            self.bad = bool(more)
            self.lines.append((name, value))


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _need(ok: object) -> None:
    if not ok:
        raise ValueError("the answer of the child breaks its contract")


def _texts(values: Any) -> list[str]:
    _need(isinstance(values, list) and all(isinstance(v, str) for v in values))
    return list(values)


def _text_of(lines: list[tuple[str, Any]], suffix: str) -> Extracted:
    (name, head), *parts = lines
    _need(name == "text" and all(n == "part" for n, _ in parts))
    text = "".join(_texts([v for _, v in parts]))
    kind = head["kind"]
    # A mail is always framed as a stranger's text, so its kind follows the name.
    _need(kind in KIND_NAMES and (kind == "eml") == (suffix == ".eml"))
    _need(len(text) <= MAX_EXTRACT_CHARS and isinstance(head["unit"], str))
    _need(_is_count(head["read"]) and (head["total"] is None or _is_count(head["total"])))
    _need(isinstance(head["stopped"], bool) and head["limit"] in ("", "text"))
    return Extracted(text=text.translate(_CONTROLS), kind=kind, unit=head["unit"][:20],
                     read=head["read"], total=head["total"], stopped=head["stopped"],
                     limit=head["limit"])


def _table_of(lines: list[tuple[str, Any]], _suffix: str) -> Table:
    (name, head), *rest = lines
    _need(name == "table" and isinstance(head["stopped"], bool))
    sheets: list[dict[str, Any]] = []
    for name, value in rest:
        if name == "sheet":
            _need(set(value) == {"name", "hidden", "total_rows", "total_cols", "cut"})
            _need(isinstance(value["name"], str) and isinstance(value["hidden"], bool))
            _need(_is_count(value["total_rows"]) and _is_count(value["total_cols"]))
            _need(isinstance(value["cut"], bool))
            # The key order of ``attachment_text._Grid.table``.
            sheets.append({"name": value["name"], "hidden": value["hidden"], "rows": [],
                           "total_rows": value["total_rows"],
                           "total_cols": value["total_cols"], "cut": value["cut"]})
        else:
            _need(name == "row")
            sheets[-1]["rows"].append(_texts(value))
    return Table(sheets=sheets, stopped=head["stopped"])


def _slides_of(lines: list[tuple[str, Any]], _suffix: str) -> Slides:
    (name, head), *rest = lines
    _need(name == "slides" and _is_count(head["total"]) and isinstance(head["stopped"], bool))
    slides: list[dict[str, Any]] = []
    for name, value in rest:
        _need(name == "slide" and set(value) == {"number", "title", "paragraphs", "notes"})
        _need(_is_count(value["number"]) and isinstance(value["title"], str))
        _texts(value["notes"])
        for para in value["paragraphs"]:
            _need(set(para) == {"text", "level"} and isinstance(para["text"], str))
            _need(_is_count(para["level"]))
        slides.append(value)
    return Slides(slides=slides, total=head["total"], stopped=head["stopped"])


_SHAPES = {"text": _text_of, "table": _table_of, "slides": _slides_of}


def _argv(spec: dict[str, Any]) -> list[str]:
    """The child's command line. A test replaces it to drive a fake child."""
    return [sys.executable, "-I", str(_WORKER), json.dumps(spec)]


def _unavailable(why: str) -> ReaderUnavailable:
    # An error and not a warning: while it lasts, no attachment reads at all.
    _log.error("attachment.reader_unavailable", why=why)
    return ReaderUnavailable(_UNAVAILABLE)


def _read(op: str, data: bytes, suffix: str) -> Any:
    """The answer of one child, or a refusal as an exception."""
    seconds = attachment_text.DEADLINE_SECONDS
    spec = {"op": op, "suffix": suffix, "seconds": seconds, "memory_bytes": MEMORY_BYTES,
            "cpu_seconds": CPU_SECONDS, "landlock_abi": LANDLOCK_ABI}
    attachment_ocr._note_unconfined()
    answer: Any = _Answer()
    got = attachment_ocr._run_blocking(
        _argv(spec), data, max(seconds, 0.0) + KILL_MARGIN_S, _NoSlot(),  # type: ignore[arg-type]
        attachment_ocr._Running(), answer,
    )
    if isinstance(got, str):
        raise _unavailable("no_start")
    if answer.fault == "unavailable":
        raise _unavailable("confinement")
    if answer.refused is not None:
        raise answer.refused
    if answer.fault is None and answer.ended and not answer.bad and answer.lines:
        try:
            return _SHAPES[op](answer.lines, suffix)
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            answer.bad = True
    why = ("flooded" if answer.flooded else "bad_answer" if answer.bad
           else "timeout" if answer.timed_out
           else "memory" if answer.fault == "memory" else "crash")
    _log.warning("attachment.reader_ended", why=why, kind=suffix, size=len(data))
    if why == "timeout":
        raise AttachmentRefused(attachment_text._TOO_SLOW)
    if why == "flooded":
        raise AttachmentRefused(_TOO_BIG)
    if why == "memory":
        # OCR draws a page in its own child, so it may still read a PDF.
        raise (FontsRefused if suffix == ".pdf" else AttachmentRefused)(_MEMORY)
    raise AttachmentRefused(_CRASHED)


def _checked(data: bytes, suffix: str, kinds: frozenset[str]) -> str:
    """*suffix*, when a reader takes it. A refusal here starts no child."""
    kind = suffix.lower()
    if kind not in kinds:
        raise AttachmentRefused(unsupported_sentence(kind))
    if len(data) > MAX_FILE_BYTES:
        raise AttachmentRefused(too_large_sentence())
    return kind


def extract_text(data: bytes, suffix: str) -> Extracted:
    """:func:`acb_skills.attachment_text.extract_text`, in a child."""
    kind = _checked(data, suffix, SUPPORTED_SUFFIXES | frozenset(LEGACY_OFFICE))
    return _read("text", data, kind)


def extract_table(data: bytes, suffix: str) -> Table:
    """:func:`acb_skills.attachment_text.extract_table`, in a child."""
    kinds = attachment_text.TABLE_SUFFIXES | frozenset({".xlsm"})
    return _read("table", data, _checked(data, suffix, kinds))


def extract_slides(data: bytes, suffix: str = ".pptx") -> Slides:
    """:func:`acb_skills.attachment_text.extract_slides`, in a child."""
    return _read("slides", data, _checked(data, suffix, frozenset({".pptx", ".odp"})))
