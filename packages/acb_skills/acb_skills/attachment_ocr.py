"""OCR of a scanned PDF and an image, in a child process (WS-67 OA-3, D116).

On 2026-10-25 the assistant named two parts from the FILE NAME of a scanned
attachment, because the reader gave no text for a scan (spec
``one_assistant_context.md`` §1, cause C1). The owner chose a library, not an
image model (D116). This module is that library's one door.

**One reader.** :func:`acb_skills.attachment_tools.parse_bounded` is the ONE
bounded parse of the process. It calls this module when the flag is on, for
a PDF whose text layer gives no words (:func:`wants_ocr`) and for a ``.png``,
``.jpg`` or ``.jpeg`` image (:func:`image_suffix`). The chat tool
``read_attachment`` and the email text route both call ``parse_bounded``, so
both get OCR and neither holds a second reader. :mod:`acb_skills.attachment_text`
stays pure: it starts no process.

**Isolation.** Pillow, PDFium, OpenCV and onnxruntime are native code that
reads untrusted bytes. None of them runs in the gateway process. The child is
``attachment_ocr_worker.py``, started as ``python -I <path>`` with the
allowlisted env of :func:`acb_common.child_env.child_env` and no secret. It
gets the bytes on stdin and writes one JSON line for each step on stdout
(:class:`_Stream`). On Linux the child caps its own memory (``RLIMIT_AS``),
its CPU time (``RLIMIT_CPU``) and its priority. Every library in it runs on
one thread, because the box has two cores.

**Confinement** (fix rounds 1 to 3). The child runs as the gateway's user.
So before it loads a library or reads one untrusted byte, it confines itself,
while it has one thread. Landlock lets it read only the Python and library
dirs, write nowhere, and not bind or connect a TCP socket (Landlock ABI
:data:`MIN_LANDLOCK_ABI`). A seccomp ALLOW list (task 6040) passes the calls
that a read makes, as spec §4.1 lists them, and refuses every other call. So
the child opens no socket, reaches no process, starts no thread and runs no
program. It may not grow a file. A Linux kernel below that ABI, a second thread, another
machine than x86-64, or a filter that does not install makes the child answer
``unavailable``, so it fails closed. The worker's docstring gives the steps.

**The child dies with its read.** It starts in a new session. The parent
kills its process group at the timeout, on a cancel, and when its answer
grows past :data:`_MAX_ANSWER_BYTES`. The parent reads stdout in chunks and
never holds more than that cap. The child writes each page when it ends it
(fix round 2), so after a time kill the parent keeps the pages that arrived.

**Fairness** (task 6040). At most :data:`MAX_OCR_CHILDREN` children live in
the process. The organizations take turns at that slot (:class:`_Turns`): the
next read is of the organization whose last read is the oldest. So a customer
waits for one read of each other customer at most, and never for the whole
queue of one. An organization holds :data:`MAX_WAITING_PER_ORG` places in the
line at most, because each place holds the bytes of a file. The organization
is the bound tenant, never an argument (R5). The wait is an ``await`` that
holds no thread. The child is an ``asyncio`` subprocess, so a read holds no
pool thread and the event loop keeps serving every other run.

**The wait budget** (fix rounds 1 and 2, task 6040). A caller can pass a
*deadline*. Then the slot wait ends :data:`_READ_S` before it, and the child
and the reap end before it too. The email text route passes one, so the
provider fetch fits in its 60 s too. With no deadline (the chat tool) the slot
wait is :data:`OCR_SLOT_WAIT_S`, and the worst case is the text parse, that
wait, the OCR kill and the reap: ``DEADLINE_SECONDS + _WAIT_MARGIN +
OCR_SLOT_WAIT_S + OCR_TIMEOUT_S + _REAP_S``, 20 + 2 + 30 + 28 + 2 = 82 s. The
watchdog of a chat run allows 300 s for one tool.

**Who gets OCR.** Only a caller that can wait. A caller with a short budget
passes ``ocr=False`` to ``parse_bounded``. The spec (§4.1) lists each caller,
and ``TestTheCallers`` fails on a new one.

**Caps.** At most :data:`MAX_OCR_PAGES` pages, each at :data:`OCR_DPI` and at
most :data:`MAX_PAGE_PIXELS` pixels. An image is at most
:data:`MAX_IMAGE_BYTES` bytes and :data:`MAX_IMAGE_PIXELS` pixels. The child
stops between two pages at :data:`OCR_SOFT_SECONDS`, so a slow scan gives the
pages that it read, and the text says how many.

**The answer.** The text starts with :data:`OCR_MARKER`, and
``Extracted.ocr`` is true. A capped read ends with a sentence that gives the
count of pages read. A refusal, a crash, a timeout and a busy slot each give
one sentence, never a traceback.

**Dark.** With ``ATTACHMENT_OCR`` off (the default) nothing here runs, and
both read paths are byte-identical to the paths before OA-3.

Fence: ``tests/unit/test_attachment_ocr.py``.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

from acb_common import get_logger
from acb_common.child_env import child_env

from acb_skills.attachment_text import (
    _CONTROLS,
    MAX_FILE_BYTES,
    PAGE_UNREADABLE,
    Extracted,
    ReaderBusy,
    text_state,
)

__all__ = [
    "IMAGES_SENTENCE",
    "IMAGE_SUFFIXES",
    "MAX_IMAGE_BYTES",
    "MAX_OCR_PAGES",
    "NO_WORDS_SENTENCE",
    "OCR_MARKER",
    "OCR_TIMEOUT_S",
    "OTHER_IMAGE_SENTENCE",
    "image_suffix",
    "no_words_sentence",
    "ocr_bounded",
    "ocr_enabled",
    "wants_ocr",
]

_log = get_logger("acb_skills.attachment_ocr")

#: The first line of every text that OCR read.
OCR_MARKER = "(Text read by OCR from a scanned file. It can hold misread words.)"

#: The image kinds that OCR reads. Pillow in the child opens PNG and JPEG only.
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg"})
#: An image with no name suffix is read by its type.
_IMAGE_MIMES = {"image/png": ".png", "image/jpeg": ".jpg"}
#: The one sentence that names the image kinds.
IMAGES_SENTENCE = "I read the text of a .png, .jpg or .jpeg image by OCR."
#: The sentence for an image of another kind, while the flag is on.
OTHER_IMAGE_SENTENCE = f"This attachment is an image of a kind that I do not read. {IMAGES_SENTENCE}"
#: The sentence for a scan in which OCR found no words.
NO_WORDS_SENTENCE = "I read this file by OCR, and OCR found no words in it."

#: The pages of one file that OCR reads.
MAX_OCR_PAGES = 15
#: The render resolution of a PDF page.
OCR_DPI = 150
#: The pixels of one rendered page or image. A4 at 150 DPI is 2.2 million.
MAX_PAGE_PIXELS = 4_000_000
#: The longest side of one rendered page or image, in pixels.
MAX_PAGE_SIDE = 4_000
#: The bytes of one image.
MAX_IMAGE_BYTES = 15 * 1024 * 1024
#: The pixels that an image header may claim. More is a decompression bomb.
#: A 48-megapixel phone photo passes.
MAX_IMAGE_PIXELS = 50_000_000
#: The text of one page that the child keeps.
MAX_PAGE_CHARS = 20_000
#: The child starts no new page after this many seconds, from its start.
#: Measured on Linux with one thread: about 5.5 s for a dense A4 page of 40
#: lines (2026-10-25).
OCR_SOFT_SECONDS = 20.0
#: The parent kills the child after this many seconds. With the text parse
#: and the slot wait, the worst case stays under 55 s (see the docstring).
OCR_TIMEOUT_S = 28.0
#: The address space of the child on Linux. A dense page peaked at 874 MB.
OCR_MEMORY_BYTES = 1536 * 1024 * 1024
#: The CPU seconds of the child on Linux. One thread, so CPU time is about
#: wall time, and the wall-clock kill comes first.
OCR_CPU_SECONDS = 40
#: The Landlock ABI that the child needs on Linux: 4 adds TCP bind and
#: connect to the file system rules. A kernel below it fails closed.
MIN_LANDLOCK_ABI = 4
#: The OCR children that live at one time in the process.
MAX_OCR_CHILDREN = 1
#: How long a read with no deadline waits for its turn, then answers busy. One
#: read holds the child for at most ``OCR_TIMEOUT_S + _REAP_S``, 30 s.
OCR_SLOT_WAIT_S = 30.0
#: The time that a read which waits for its turn keeps for itself. A cold
#: child took 10 s for one page on the box (2026-12-10).
_READ_S = 12.0
#: The reads of one organization that may wait in the line.
MAX_WAITING_PER_ORG = 4
_SLOT_POLL_S = 0.1
#: The bytes of the child's answer that the parent reads. One more byte kills
#: the child (fix round 1, P1: a child that wrote 600 MB once grew the parent
#: by 870 MB).
_MAX_ANSWER_BYTES = 4 * 1024 * 1024
#: The bytes of one read of the child's stdout.
_CHUNK = 64 * 1024
#: The longest wait for a killed child to end. It is part of the budget.
_REAP_S = 2.0
#: The least time that a child gets. With less left before a caller's
#: deadline, the read answers the timeout sentence and starts no child.
_MIN_OCR_S = 5.0

#: Each library in the child runs on one thread. glibc keeps two malloc
#: arenas, which took the address space from 3.0 GB to 0.9 GB. None of these
#: names holds a secret.
#:
#: ⚠️ ``ORT_DISABLE_TELEMETRY`` is not optional (task 6040). The telemetry of
#: onnxruntime 1.30 runs ``sh`` to name the machine, and it starts a thread. About
#: 8 s later that thread starts a second one. The child may start none, so
#: that raised, and the child died of SIGSEGV: each read of more than some
#: pages failed. It also wants to send to Microsoft, which the filter stops.
_CHILD_VALUES = {
    "OMP_NUM_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "MALLOC_ARENA_MAX": "2",
    "ORT_DISABLE_TELEMETRY": "1",
}

_WORKER = Path(__file__).resolve().with_name("attachment_ocr_worker.py")
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"

_BUSY = "I am reading another file now. Try again in a minute."
_TOO_SLOW = (
    "Reading the scanned pages took too long, so I stopped. Ask the member "
    "for a shorter file or a text copy."
)
_NO_START = "The OCR reader could not start. Try again in a moment."
_FAILED = "I could not read the scanned pages of this file."
_REASONS = {
    "password": "This PDF has a password, so I cannot read its scanned pages.",
    "broken": "I could not read this file. It can be damaged.",
    "pixels": (
        f"This image has more than {MAX_IMAGE_PIXELS // 1_000_000} million "
        "pixels, so I did not read it."
    ),
    "size": f"This image is larger than {MAX_IMAGE_BYTES // (1024 * 1024)} MB, so I did not read it.",
    "unavailable": (
        "I cannot read scanned files on this server, because it cannot isolate "
        "the OCR reader."
    ),
}
_NOT_AN_IMAGE = (
    "I could not read this file as an image. Its name says image, but its "
    "content is a different kind of file."
)


def ocr_enabled() -> bool:
    """True when ``ATTACHMENT_OCR`` is on. THE one reader. It fails closed."""
    try:
        from acb_common import get_settings

        return bool(getattr(get_settings(), "attachment_ocr", False))
    except Exception:  # a fault in the settings read is off
        _log.warning("attachment_ocr.flag_read_failed")
        return False


def image_suffix(suffix: str, mime: str = "") -> str | None:
    """The image suffix that OCR reads for this file, else ``None``.

    A name suffix decides alone. With no name suffix, the type decides. With
    the flag off it is always ``None``.
    """
    if not ocr_enabled():
        return None
    named = (suffix or "").lower()
    if named:
        return named if named in IMAGE_SUFFIXES else None
    return _IMAGE_MIMES.get((mime or "").split(";", 1)[0].strip().lower())


def wants_ocr(got: Extracted) -> bool:
    """True for a PDF whose text layer gave no words, while the flag is on."""
    return got.kind == "pdf" and not got.ocr and text_state(got) != "words" and ocr_enabled()


# ── The child slot ───────────────────────────────────────────────────────────

_SLOT = threading.BoundedSemaphore(MAX_OCR_CHILDREN)
#: The child of a loop that cannot spawn one (the Windows selector loop of a
#: dev server) runs here, never on the default executor.
_POOL = ThreadPoolExecutor(max_workers=MAX_OCR_CHILDREN, thread_name_prefix="attachment-ocr")


class _Held:
    """One held child slot, released once.

    The slot is process-wide, never per event loop, so a second loop in the
    process cannot start a second child. A child that a thread waits on keeps
    the slot until that thread ends, also when the caller was cancelled.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._held = True
        self.thread_owns = False

    def release(self) -> None:
        with self._lock:
            if not self._held:
                return
            self._held = False
        _SLOT.release()


class _Place:
    """One read that waits for its turn."""

    def __init__(self, org: str, until: float) -> None:
        self.org = org
        #: Past this time the place counts for nothing, so a loop that died
        #: with a read in the line cannot stop the line.
        self.until = until


class _Turns:
    """The line in front of the one child slot (task 6040).

    The organization whose last read is the oldest goes first, and its reads
    go in the order that they came. One organization that reads many files
    then never makes another wait for more than one of them. The line is in
    memory and is of the process, as the slot is. A lock guards it, because
    the process can run more than one loop.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._line: list[_Place] = []
        #: The number of the last read of each organization.
        self._last: dict[str, int] = {}
        self._reads = 0

    def join(self, org: str, wait: float) -> _Place | None:
        """A place in the line, or ``None`` when *org* has too many in it."""
        with self._lock:
            if sum(p.org == org for p in self._line) >= MAX_WAITING_PER_ORG:
                return None
            place = _Place(org, time.monotonic() + wait + 1.0)
            self._line.append(place)
            return place

    def take(self, place: _Place) -> bool:
        """True when it is the turn of *place* and the slot was free."""
        with self._lock:
            now = time.monotonic()
            # ``min`` keeps the first of equals, so the line order decides.
            first = min(
                (p for p in self._line if p is place or p.until > now),
                key=lambda p: self._last.get(p.org, 0), default=None,
            )
            if first is not place or not _SLOT.acquire(blocking=False):
                return False
            self._line.remove(place)
            self._reads += 1
            self._last[place.org] = self._reads
            return True

    def leave(self, place: _Place) -> None:
        with self._lock:
            if place in self._line:
                self._line.remove(place)


_TURNS = _Turns()


def _org() -> str:
    """The tenant that the request or the run bound, or ``""``. Never an
    argument (R5). Reads with no tenant share one lane."""
    try:
        from acb_common.db import current_tenant

        return str(current_tenant() or "")
    except Exception:  # a fault here never stops a read
        return ""


async def _take_slot(wait: float, org: str = "") -> _Held | None:
    """The child slot, when the turn of *org* comes within *wait* seconds."""
    loop = asyncio.get_running_loop()
    end = loop.time() + wait
    place = _TURNS.join(org, wait)
    if place is None:
        return None
    try:
        while not _TURNS.take(place):
            if loop.time() >= end:
                return None
            await asyncio.sleep(_SLOT_POLL_S)
        return _Held()
    finally:
        _TURNS.leave(place)  # also when the caller was cancelled


# ── The child ────────────────────────────────────────────────────────────────


def _spec(kind: str, max_bytes: int, soft_seconds: float | None = None) -> dict[str, Any]:
    """The caps that the child applies. Read at each call, so a test can lower them."""
    return {
        "kind": kind,
        "max_bytes": max_bytes,
        "max_pages": MAX_OCR_PAGES,
        "dpi": OCR_DPI,
        "max_page_pixels": MAX_PAGE_PIXELS,
        "max_page_side": MAX_PAGE_SIDE,
        "max_image_pixels": MAX_IMAGE_PIXELS,
        "max_page_chars": MAX_PAGE_CHARS,
        "soft_seconds": OCR_SOFT_SECONDS if soft_seconds is None else soft_seconds,
        "memory_bytes": OCR_MEMORY_BYTES,
        "cpu_seconds": OCR_CPU_SECONDS,
        "landlock_abi": MIN_LANDLOCK_ABI,
    }


def _worker_argv(spec: dict[str, Any]) -> list[str]:
    """The child's command line. A test replaces it to drive a fake child."""
    return [sys.executable, "-I", str(_WORKER), json.dumps(spec)]


def _child_env() -> dict[str, str]:
    """The child's env: the ``child_env`` allowlist and :data:`_CHILD_VALUES`.

    The gateway env holds the database URLs, the provider keys and the
    internal bearer. A child that reads untrusted bytes must not hold them
    (WS-49 BH-1).
    """
    return child_env(extra=_CHILD_VALUES)


class _Stream:
    """The child's answer, one JSON line at a time, as it arrives.

    The child writes one object on each line and flushes it (fix round 2):
    ``{"total": N}``, then ``{"page": text}`` for each page (``null`` for a
    page that did not render), then ``{"end": stop}``. A refusal is
    ``{"refused": code}``. So when the parent kills a slow child, it keeps
    each page that arrived. Any other line makes the answer ``bad``. The
    bytes of all lines are capped at :data:`_MAX_ANSWER_BYTES`.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()
        self.size = 0
        self.total: int | None = None
        self.pages: list[str | None] = []
        self.end: str | None = None
        self.ended = False
        self.refused: str | None = None
        self.bad = False
        self.flooded = False
        self.timed_out = False

    def feed(self, chunk: bytes) -> bool:
        """Take *chunk*. ``False`` when the answer passed the cap, or when a
        line broke the contract: the caller then kills the child at once,
        and parses no more of it (fix round 3)."""
        if self.flooded or self.bad:
            return False
        self.size += len(chunk)
        if self.size > _MAX_ANSWER_BYTES:
            self.flooded = True
            return False
        self._buffer += chunk
        while not self.bad and (cut := self._buffer.find(b"\n")) >= 0:
            line = bytes(self._buffer[:cut])
            del self._buffer[: cut + 1]
            self._line(line)
        return not self.bad

    def _line(self, raw: bytes) -> None:
        if self.bad or self.ended or self.refused is not None:
            self.bad = True
            return
        try:
            item = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self.bad = True
            return
        if not isinstance(item, dict) or len(item) != 1:
            self.bad = True
            return
        (name, value), = item.items()
        if name == "refused" and isinstance(value, str):
            self.refused = value
        elif name == "total" and self.total is None and _is_count(value):
            self.total = value
        elif name == "page" and self.total is not None and (value is None or isinstance(value, str)):
            if len(self.pages) >= min(self.total, MAX_OCR_PAGES):
                self.bad = True  # the child never reads more than the cap
            else:
                self.pages.append(None if value is None else _clean(value))
        elif name == "end" and self.total is not None and value in (None, "pages", "time"):
            self.end, self.ended = value, True
        else:
            self.bad = True


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _kill_group(proc: Any) -> None:
    """Kill the child and, on POSIX, its process group.

    The child starts in a new session, so its group id is its pid. A kill
    of the pid follows, for a child that has not called ``setsid`` yet. The
    caller reaps it. A child that has gone already is no error.
    """
    if os.name == "posix":
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
    with contextlib.suppress(OSError):
        proc.kill()


_ALREADY_LOGGED_UNCONFINED: list[bool] = []


def _note_unconfined() -> None:
    """Log once that this system has no Landlock (a dev box, never the box)."""
    if sys.platform != "linux" and not _ALREADY_LOGGED_UNCONFINED:
        _ALREADY_LOGGED_UNCONFINED.append(True)
        _log.warning("attachment_ocr.unconfined", platform=sys.platform)


class _Running:
    """The child of the blocking path, so that a cancel can kill it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Any = None
        self._cancelled = False

    def started(self, proc: Any) -> None:
        with self._lock:
            self._proc = proc
            cancelled = self._cancelled
        if cancelled:
            _kill_group(proc)

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            proc = self._proc
        if proc is not None and proc.poll() is None:
            _kill_group(proc)


def _feed_blocking(stdin: Any, data: bytes) -> None:
    with contextlib.suppress(OSError, ValueError):
        stdin.write(data)
    with contextlib.suppress(OSError, ValueError):
        stdin.close()


def _read_blocking(stdout: Any, stream: _Stream) -> None:
    """Feed stdout to *stream* until the end, or until it passes the cap or
    a line breaks the contract. The caller then kills the child."""
    while chunk := stdout.read1(_CHUNK):
        if not stream.feed(chunk):
            return


def _run_blocking(
    argv: list[str], data: bytes, timeout: float, held: _Held, running: _Running,
    stream: _Stream,
) -> _Stream | str:
    """The child, for a loop that cannot spawn one (a Windows dev server).

    It runs on :data:`_POOL`, and releases the slot when it ends. A timer
    kills the child at *timeout*, and a cancel of the caller kills it at once
    through *running*. A flood kills it at the cap.
    """
    try:
        try:
            proc = subprocess.Popen(  # our own worker file, no shell
                argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, env=_child_env(), start_new_session=True,
            )
        except OSError:
            return _NO_START
        running.started(proc)
        expired = threading.Event()

        def _expire() -> None:
            expired.set()
            _kill_group(proc)

        timer = threading.Timer(timeout, _expire)
        timer.daemon = True
        timer.start()
        feeder = threading.Thread(target=_feed_blocking, args=(proc.stdin, data), daemon=True)
        feeder.start()
        try:
            _read_blocking(proc.stdout, stream)
        finally:
            timer.cancel()
            if proc.poll() is None:
                _kill_group(proc)
            proc.wait()
            with contextlib.suppress(OSError):
                proc.stdout.close()
        stream.timed_out = expired.is_set()
        return stream
    finally:
        held.release()


async def _feed(stdin: Any, data: bytes) -> None:
    """Write *data* to the child, and close its stdin. A child that stopped
    reading is no error: its answer decides."""
    try:
        stdin.write(data)
        await stdin.drain()
    except (OSError, RuntimeError):
        pass
    finally:
        with contextlib.suppress(Exception):
            stdin.close()


async def _talk(proc: Any, data: bytes, stream: _Stream) -> None:
    """Feed the child, and give its stdout to *stream* up to the cap."""
    feed = asyncio.ensure_future(_feed(proc.stdin, data))
    try:
        while chunk := await proc.stdout.read(_CHUNK):
            if not stream.feed(chunk):
                _kill_group(proc)
                return
        await proc.wait()
    finally:
        feed.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await feed


async def _reap(proc: Any, stream: _Stream | None = None) -> None:
    """Wait for a killed child, within :data:`_REAP_S`.

    After a kill, stdout holds bytes that nobody read. On Windows,
    ``Process.wait()`` then returns only when that pipe closes, so the wait
    ran to the reap bound (the flood fence found it there). On Linux the
    wait ends without it. So the rest of stdout is read on every system: the
    child is dead, so that ends. ``test_the_reap_drains_the_pipe`` checks
    that the pipe is at its end. The bytes go to *stream* (fix round 3), so
    a page that ended just before a time kill is kept. A stream that is
    flooded or bad takes no more, and the bytes are thrown away.
    """
    async def _drain_and_wait() -> None:
        with contextlib.suppress(Exception):
            while chunk := await proc.stdout.read(_CHUNK):
                if stream is not None:
                    stream.feed(chunk)
        await proc.wait()

    try:
        await asyncio.wait_for(_drain_and_wait(), _REAP_S)
    except TimeoutError:
        _log.warning("attachment_ocr.reap_timeout", pid=proc.pid)


async def _run_child(
    data: bytes, spec: dict[str, Any], held: _Held, timeout: float,
) -> _Stream | str:
    """The child's answer as a :class:`_Stream`, or a sentence when it did
    not start.

    The child's process group is killed and the child reaped on a timeout,
    on a cancel of the caller and on an answer past the cap, so no OCR
    outlives its read. The pages that arrived before a kill stay in the
    stream.
    """
    _note_unconfined()
    argv = _worker_argv(spec)
    stream = _Stream()
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=_child_env(),
            start_new_session=True,
        )
    except NotImplementedError:
        loop = asyncio.get_running_loop()
        running = _Running()
        job = loop.run_in_executor(
            _POOL, _run_blocking, argv, data, timeout, held, running, stream,
        )
        held.thread_owns = True
        try:
            return await asyncio.shield(job)
        except asyncio.CancelledError:
            running.cancel()
            raise
    except OSError:
        return _NO_START
    try:
        await asyncio.wait_for(_talk(proc, data, stream), timeout)
    except TimeoutError:
        stream.timed_out = True
    finally:
        if proc.returncode is None:
            _kill_group(proc)
        # Always: a child that exited can still hold an unread pipe open.
        await _reap(proc, stream)
    return stream


# ── The answer ───────────────────────────────────────────────────────────────


def _clean(text: object) -> str:
    """One page's text with no control character, within the page cap."""
    return str(text).translate(_CONTROLS)[:MAX_PAGE_CHARS].strip()


def no_words_sentence(got: Extracted) -> str:
    """The sentence for a read in which OCR found no words.

    A read that the page cap stopped says how many pages OCR read (fix round
    2), so the member never reads "no words" for a file that holds more.
    """
    if got.total and got.read < got.total:
        return (
            f"I read the first {got.read} of {got.total} pages of this file by OCR, "
            "and OCR found no words in them."
        )
    return NO_WORDS_SENTENCE


def _image_answer(pages: list[str | None]) -> Extracted | str:
    if not pages or pages[0] is None:
        return _FAILED  # the image did not read, so "no words" would be false
    body = f"{OCR_MARKER}\n{pages[0]}" if pages[0] else ""
    return Extracted(text=body, kind="image", unit="image", read=1, total=1,
                     stopped=False, ocr=True)


def _pdf_answer(
    pages: list[str | None], total: int, stop: str | None, text_layer: Extracted | None,
) -> Extracted | str:
    parts = [OCR_MARKER]
    words = 0
    for number, page in enumerate(pages, 1):
        head = f"[Page {number}]"
        if page is None:
            parts.append(f"{head}\n{PAGE_UNREADABLE}")
        elif page:
            parts.append(f"{head}\n{page}")
            words += len(page)
        else:
            parts.append(head)
    read = len(pages)
    if not words:
        if stop == "time":
            return _TOO_SLOW
        if any(page is None for page in pages):
            # A page that did not render can hold words, so "OCR found no
            # words" would be false, and the email route caches it for an
            # hour (fix round 2). A sentence is not cached.
            return _FAILED
        if text_layer is not None:
            return replace(text_layer, ocr=True, read=read, total=total, stopped=read < total)
        return Extracted(text="", kind="pdf", unit="page", read=read, total=total,
                         stopped=read < total, ocr=True)
    if stop == "pages":
        parts.append(
            f"(OCR read the first {read} of {total} pages. It reads at most "
            f"{MAX_OCR_PAGES} pages of one file.)"
        )
    elif stop == "time":
        parts.append(
            f"(OCR read the first {read} of {total} pages, and then it reached its time limit.)"
        )
    return Extracted(text="\n".join(parts), kind="pdf", unit="page", read=read, total=total,
                     stopped=read < total, ocr=True)


def _answer_of(
    stream: _Stream, kind: str, text_layer: Extracted | None,
) -> Extracted | str:
    """The answer that the parent gives for what the child wrote."""
    if stream.flooded:
        _log.warning("attachment_ocr.answer_too_large")
        return _FAILED
    if stream.bad:
        _log.warning("attachment_ocr.bad_answer", kind=kind)
        return _FAILED
    if stream.refused is not None:
        return _REASONS.get(stream.refused, _FAILED)
    if stream.ended:
        stop = stream.end
    elif stream.timed_out and stream.total is not None and stream.pages:
        stop = "time"  # the kill came during a page: keep the pages before it
    elif stream.timed_out:
        return _TOO_SLOW
    else:
        _log.warning("attachment_ocr.no_end", kind=kind)  # a crash or an abort
        return _FAILED
    total = stream.total if stream.total is not None else 0
    if kind == "image":
        if stop == "time" and not stream.pages:
            return _TOO_SLOW
        return _image_answer(stream.pages)
    return _pdf_answer(stream.pages, total, stop, text_layer)


async def ocr_bounded(
    data: bytes, suffix: str, *, text_layer: Extracted | None = None,
    deadline: float | None = None,
) -> Extracted | str:
    """The text that OCR reads in *data*, or one sentence that says why not.

    *suffix* is ``.pdf`` or an image suffix of :data:`IMAGE_SUFFIXES`.
    *text_layer* is what the text reader gave for the PDF. When OCR finds no
    words, the answer is that, marked ``ocr``. *deadline* is a time of the
    running loop: the slot wait, the child and the reap all end before it,
    and too little time left gives the timeout sentence at once. It never
    raises: a refusal, a turn that did not come in time (``ReaderBusy``), a
    crash, a timeout and a bug each give one sentence.
    """
    kind = "pdf" if suffix.lower() == ".pdf" else "image"
    if kind == "image":
        if len(data) > MAX_IMAGE_BYTES:
            return _REASONS["size"]
        if not data.startswith((_PNG_MAGIC, _JPEG_MAGIC)):
            return _NOT_AN_IMAGE
    max_bytes = MAX_FILE_BYTES if kind == "pdf" else MAX_IMAGE_BYTES
    loop = asyncio.get_running_loop()

    def _left() -> float:
        return math.inf if deadline is None else deadline - loop.time()

    # The least time worth a child. A test that lowers OCR_TIMEOUT_S still
    # starts one, and only a caller's deadline can cut the time below it.
    least = min(_MIN_OCR_S, OCR_TIMEOUT_S)
    if _left() - _REAP_S < least:
        return _TOO_SLOW
    # A caller with a deadline waits for its turn as long as a read still fits.
    wait = OCR_SLOT_WAIT_S if deadline is None else max(0.0, _left() - _REAP_S - _READ_S)
    held = await _take_slot(wait, _org())
    if held is None:
        _log.info("attachment_ocr.busy", kind=kind, size=len(data), wait=round(wait, 1))
        return ReaderBusy(_BUSY)
    timeout = min(OCR_TIMEOUT_S, _left() - _REAP_S)
    if timeout < least:
        held.release()
        return _TOO_SLOW
    soft = max(1.0, min(OCR_SOFT_SECONDS, timeout - (OCR_TIMEOUT_S - OCR_SOFT_SECONDS)))
    started = time.monotonic()
    try:
        answer = await _run_child(data, _spec(kind, max_bytes, soft), held, timeout)
    except Exception as exc:  # a bug here is a refusal, never a crash
        _log.warning("attachment_ocr.failed", kind=kind, error=type(exc).__name__)
        return _FAILED
    finally:
        if not held.thread_owns:
            held.release()
    ms = int((time.monotonic() - started) * 1000)
    if isinstance(answer, str):
        _log.info("attachment_ocr.refused", kind=kind, size=len(data), ms=ms, why=answer[:40])
        return answer
    result = _answer_of(answer, kind, text_layer)
    _log.info("attachment_ocr.read", kind=kind, size=len(data), ms=ms, pages=len(answer.pages),
              total=answer.total, stop=answer.end, timed_out=answer.timed_out,
              answered=not isinstance(result, str))
    return result
