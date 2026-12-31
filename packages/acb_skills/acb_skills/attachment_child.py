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

**A large file** (task 6227) has its own doors, :func:`extract_text_file`,
:func:`extract_table_file` and :func:`extract_slides_file`. The gateway's email
text route calls the first for a file of more than 15 MB, with
``EMAIL_LARGE_ATTACHMENT_READ_ORGS`` on. A chat file above
``attachment_text.MAX_FILE_BYTES`` reads through them too (task 7362, no flag).
The file lies on disk, and the feeder
of ``_run_blocking`` copies it to the child in chunks, so the gateway never
holds it whole. The same child reads it, with the caps of :data:`LARGE_LIMITS`.

Fence: ``tests/unit/test_attachment_child.py`` and
``tests/unit/test_email_attachment_large_read.py``.
"""
from __future__ import annotations

import contextlib
import contextvars
import functools
import json
import signal
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from acb_common import get_logger

from acb_skills import attachment_mail, attachment_ocr, attachment_text
from acb_skills.attachment_text import (
    _CONTROLS,
    KIND_NAMES,
    MAX_EXTRACT_CHARS,
    MAX_FILE_BYTES,
    READ_SUFFIXES,
    SLIDE_SUFFIXES,
    AttachmentRefused,
    Extracted,
    FontsRefused,
    Slides,
    Table,
    too_large_sentence,
    unsupported_sentence,
)

__all__ = [
    "ReaderEnded",
    "ReaderUnavailable",
    "check",
    "extract_slides",
    "extract_slides_file",
    "extract_table",
    "extract_table_file",
    "extract_text",
    "extract_text_file",
    "killed_with_caller",
]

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
#: The bytes of one line. JSON of 1 MB can take 25 MB of objects, and a piece of a
#: text has at most 0.4 MB. The worker cuts a long row.
MAX_LINE_BYTES = 1024 * 1024
#: The cells of a table, and the paragraphs and notes of a deck, in one answer.
MAX_ANSWER_ITEMS = attachment_text.TABLE_MAX_TOTAL_CELLS
#: The exit code of a child that ran out of memory.
EXIT_MEMORY = 71
#: Landlock for the file system. Seccomp closes the network with no Landlock rule.
LANDLOCK_ABI = 1
#: The caps of a large read (task 6227): the bytes of the file, the address
#: space and the CPU seconds of its child, and the seconds of its parse. One
#: large read runs at a time in the gateway, so one child can have this much.
LARGE_MAX_FILE_BYTES = 100 * 1024 * 1024
LARGE_MEMORY_BYTES = 1024 * 1024 * 1024
LARGE_CPU_SECONDS = 60
LARGE_DEADLINE_SECONDS = 30.0
LARGE_LIMITS = {"memory_bytes": LARGE_MEMORY_BYTES, "cpu_seconds": LARGE_CPU_SECONDS,
                "max_file_bytes": LARGE_MAX_FILE_BYTES}
_UNITS = frozenset({"line", "paragraph", "cell", "slide", "page", "mail", "file name"})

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
    "in a few minutes. If it still does not start, tell the support team."
)


class ReaderUnavailable(RuntimeError):
    """No child started, or it could not confine itself. This says nothing about
    the file, so no caller may keep it as an answer about the file."""


class ReaderEnded(ReaderUnavailable):
    """The child ended with no answer: a signal that we did not send, such as an
    out-of-memory kill of the kernel or a release, or a worker that is gone. The
    file can be the cause too, so a caller bounds its tries."""


#: The child of this call, so that the caller can kill it.
_CHILD: contextvars.ContextVar[Any] = contextvars.ContextVar("attachment_child", default=None)


@contextlib.contextmanager
def killed_with_caller() -> Iterator[None]:
    """The child that the block starts dies when the block ends by an exception,
    such as the cancel of its request. A worker thread gets it with the context."""
    running = attachment_ocr._Running()
    token = _CHILD.set(running)
    try:
        yield
    except BaseException:
        running.cancel()
        raise
    finally:
        _CHILD.reset(token)


@functools.cache
def _sentences() -> frozenset[str]:
    return attachment_text.refusal_sentences() | {
        attachment_mail._NOT_MAIL, attachment_mail._TOO_COMPLEX}


class _NoSlot:
    """``attachment_ocr._run_blocking`` gives a slot back. The caller has it here."""

    def release(self) -> None:
        return


class _Answer:
    """The lines of one child, checked as they arrive."""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._size = 0
        self._items = 0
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
        if start + len(chunk) > MAX_LINE_BYTES and b"\n" not in chunk:
            self.flooded = True
            return False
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
            if not isinstance(said, str) or said not in _sentences():
                self.bad = True  # it reaches the model, so it is one of ours
            else:
                kind = FontsRefused if item.get("fonts") is True else AttachmentRefused
                self.refused, self.ended = kind(said), True
        elif "fault" in item:
            self.fault, self.ended = str(item["fault"])[:20], True
        elif "end" in item:
            self.ended = True
        else:
            (name, value), *more = item.items()
            try:
                _need(not more)
                # At once, so that a hostile line is not kept until the end.
                self._items += _checked_line(name, value)
                _need(self._items <= MAX_ANSWER_ITEMS)
            except (ValueError, KeyError, TypeError, AttributeError):
                self.bad = True
                return
            self.lines.append((name, value))


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _need(ok: object) -> None:
    if not ok:
        raise ValueError("the answer of the child breaks its contract")


def _texts(values: Any) -> list[str]:
    _need(isinstance(values, list) and all(isinstance(v, str) for v in values))
    return list(values)


_SHEET = {"name": str, "hidden": bool, "total_rows": int, "total_cols": int, "cut": bool}
_HEADS = {"text", "table", "slides", "sheet"}


def _checked_line(name: str, value: Any) -> int:
    """The items in one line of the answer. ``ValueError`` when it breaks the shape."""
    if name == "part":
        _need(isinstance(value, str))
        return 0
    if name in ("row", "cells"):
        return len(_texts(value))
    if name == "slide":
        _need(set(value) == {"number", "title", "paragraphs", "notes"})
        _need(_is_count(value["number"]) and isinstance(value["title"], str))
        _need(isinstance(value["paragraphs"], list))
        for para in value["paragraphs"]:
            _need(set(para) == {"text", "level"} and isinstance(para["text"], str))
            _need(_is_count(para["level"]))
        return len(value["paragraphs"]) + len(_texts(value["notes"]))
    _need(name in _HEADS and isinstance(value, dict) and len(value) <= 6)
    _need(all(v is None or isinstance(v, str | int) for v in value.values()))
    return 0


def _text_of(lines: list[tuple[str, Any]], suffix: str) -> Extracted:
    (name, head), *parts = lines
    _need(name == "text" and all(n == "part" for n, _ in parts))
    text = "".join(_texts([v for _, v in parts]))
    kind = head["kind"]
    # A mail is always framed as a stranger's text, so its kind follows the name.
    _need(kind in KIND_NAMES)
    _need(all((kind == mail) == (suffix == f".{mail}") for mail in ("eml", "msg")))
    _need(len(text) <= MAX_EXTRACT_CHARS and head["unit"] in _UNITS)
    _need(_is_count(head["read"]) and (head["total"] is None or _is_count(head["total"])))
    _need(isinstance(head["stopped"], bool) and head["limit"] in ("", "text"))
    return Extracted(text=text.translate(_CONTROLS), kind=kind, unit=head["unit"],
                     read=head["read"], total=head["total"], stopped=head["stopped"],
                     limit=head["limit"])


def _table_of(lines: list[tuple[str, Any]], _suffix: str) -> Table:
    (name, head), *rest = lines
    _need(name == "table" and isinstance(head["stopped"], bool))
    sheets: list[dict[str, Any]] = []
    for name, value in rest:
        if name == "sheet":
            _need({k: type(v) for k, v in value.items()} == _SHEET)
            _need(value["total_rows"] >= 0 and value["total_cols"] >= 0)
            # The key order of ``attachment_text._Grid.table``.
            sheets.append({"name": value["name"], "hidden": value["hidden"], "rows": [],
                           "total_rows": value["total_rows"],
                           "total_cols": value["total_cols"], "cut": value["cut"]})
        elif name == "cells":
            sheets[-1]["rows"][-1].extend(value)
        else:
            _need(name == "row")
            sheets[-1]["rows"].append(value)
    return Table(sheets=sheets, stopped=head["stopped"])


def _slides_of(lines: list[tuple[str, Any]], _suffix: str) -> Slides:
    (name, head), *rest = lines
    _need(name == "slides" and _is_count(head["total"]) and isinstance(head["stopped"], bool))
    slides: list[dict[str, Any]] = []
    for name, value in rest:
        _need(name == "slide")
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


def _read(
    op: str, data: bytes | Path, suffix: str, size: int | None = None,
    seconds: float | None = None,
) -> Any:
    """The answer of one child, or a refusal as an exception.

    *data* is bytes, or a :class:`~pathlib.Path` of a large file of *size*
    bytes (task 6227). Only a ``Path`` gets the caps of :data:`LARGE_LIMITS`,
    so anything else fails closed to the small caps. A large read has
    *seconds* for its parse, at most :data:`LARGE_DEADLINE_SECONDS`. Bytes get
    the spec of before, key for key.
    """
    large = isinstance(data, Path)
    if not large:
        seconds = attachment_text.DEADLINE_SECONDS
    elif seconds is None or seconds > LARGE_DEADLINE_SECONDS:
        seconds = LARGE_DEADLINE_SECONDS
    spec = {"op": op, "suffix": suffix, "seconds": seconds, "memory_bytes": MEMORY_BYTES,
            "cpu_seconds": CPU_SECONDS, "landlock_abi": LANDLOCK_ABI}
    if large:
        spec.update(LARGE_LIMITS)
    attachment_ocr._note_unconfined()
    answer: Any = _Answer()
    running = _CHILD.get() or attachment_ocr._Running()
    got = attachment_ocr._run_blocking(
        _argv(spec), data, max(seconds, 0.0) + KILL_MARGIN_S, _NoSlot(),  # type: ignore[arg-type]
        running, answer,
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
    code = getattr(running._proc, "returncode", None)
    why = ("cancelled" if running._cancelled
           else "flooded" if answer.flooded else "bad_answer" if answer.bad
           else "timeout" if answer.timed_out or code == -getattr(signal, "SIGXCPU", 0)
           else "memory" if code == EXIT_MEMORY
           else "crash" if answer.ended else "no_answer")
    size = size if large else len(data)
    _log.warning("attachment.reader_ended", why=why, kind=suffix, size=size, code=code)
    if why == "timeout":
        raise AttachmentRefused(attachment_text._TOO_SLOW)
    if why == "flooded":
        raise AttachmentRefused(_TOO_BIG)
    if why == "memory":
        # OCR draws a page in its own child, so it may still read a PDF.
        raise (FontsRefused if suffix == ".pdf" else AttachmentRefused)(_MEMORY)
    if why in ("no_answer", "cancelled"):
        raise ReaderEnded(_CRASHED)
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
    kind = _checked(data, suffix, READ_SUFFIXES)
    return _read("text", data, kind)


def large_too_large_sentence() -> str:
    """The refusal of a file over :data:`LARGE_MAX_FILE_BYTES`."""
    return (
        f"This file is too large. I read files of at most {LARGE_MAX_FILE_BYTES // 1_048_576} "
        "MB. Attach a smaller file, or a part of it."
    )


def extract_text_file(
    path: Path, size: int, suffix: str, seconds: float | None = None,
) -> Extracted:
    """The text of a large file on disk, in a child (task 6227).

    The feeder copies *path* to the child in chunks. *size* is the count of
    its bytes. The child gets :data:`LARGE_LIMITS`, and a parse of *seconds*,
    at most :data:`LARGE_DEADLINE_SECONDS`. A file over
    :data:`LARGE_MAX_FILE_BYTES` starts no child. There is no OCR here.
    """
    kind = _checked_file(size, suffix, READ_SUFFIXES)
    return _read("text", Path(path), kind, size, seconds)


_TABLE_KINDS = attachment_text.TABLE_SUFFIXES | frozenset({".xlsm"})


def extract_table(data: bytes, suffix: str) -> Table:
    """:func:`acb_skills.attachment_text.extract_table`, in a child."""
    return _read("table", data, _checked(data, suffix, _TABLE_KINDS))


def _checked_file(size: int, suffix: str, kinds: frozenset[str]) -> str:
    """:func:`_checked` for a large file on disk of *size* bytes."""
    kind = suffix.lower()
    if kind not in kinds:
        raise AttachmentRefused(unsupported_sentence(kind))
    if size > LARGE_MAX_FILE_BYTES:
        raise AttachmentRefused(large_too_large_sentence())
    return kind


def extract_table_file(
    path: Path, size: int, suffix: str, seconds: float | None = None,
) -> Table:
    """:func:`extract_table` of a large file on disk, with :data:`LARGE_LIMITS`."""
    kind = _checked_file(size, suffix, _TABLE_KINDS)
    return _read("table", Path(path), kind, size, seconds)


def extract_slides_file(
    path: Path, size: int, suffix: str, seconds: float | None = None,
) -> Slides:
    """:func:`extract_slides` of a large file on disk, with :data:`LARGE_LIMITS`."""
    kind = _checked_file(size, suffix, SLIDE_SUFFIXES)
    return _read("slides", Path(path), kind, size, seconds)


def extract_slides(data: bytes, suffix: str = ".pptx") -> Slides:
    """:func:`acb_skills.attachment_text.extract_slides`, in a child."""
    return _read("slides", data, _checked(data, suffix, SLIDE_SUFFIXES))


#: A PDF of one page with no words. Its read loads each library of the child.
_CHECK_PDF = (
    b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
    b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 9 9] >>\nendobj\n"
    b"trailer\n<< /Root 1 0 R /Size 4 >>\nstartxref\n0\n%%EOF\n"
)


#: The tries of :func:`check`, because a busy box is no fault of the reader.
CHECK_TRIES = 3
CHECK_PAUSE_S = 2.0


def check() -> bool:
    """True when a child reads a tiny text file, with two names, and a tiny PDF on this system.

    The deploy calls it before it restarts the gateway
    (``scripts/attachment_reader_check.py``), and the gateway calls it once at
    its start, in a thread. It logs an error when the last try fails.
    """
    why = ""
    for attempt in range(CHECK_TRIES):
        if attempt:
            time.sleep(CHECK_PAUSE_S)
        try:
            # The name .xls loads the libraries of an old Office file.
            if (extract_text(b"ok", ".txt").text == "ok"
                    and extract_text(b"ok", ".xls").text == "ok"
                    and extract_text(_CHECK_PDF, ".pdf").read == 1):
                return True
            why = "wrong_answer"
        except Exception as exc:  # each fault is the answer of the check
            why = f"{type(exc).__name__}: {exc}"[:200]
    _log.error("attachment.reader_unavailable", why=why, at="check")
    return False
