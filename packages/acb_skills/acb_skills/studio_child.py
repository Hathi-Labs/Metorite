"""The gate of each heavy check of a Studio app (STU-ISO-1, task 7363).

The gateway is ONE process for all organizations. A Studio app holds up to 5 MiB in
2,000 files and a manifest of 1 MiB, and its checks are pure Python. A thread does
not isolate them: it shares the interpreter lock, the memory and the thread pool
with each request of each other company. So a check of a LARGE app runs in a child
process, and the size decides (:func:`needs_child`):

* **Small** (:data:`CHILD_AT` of weight or less): the check runs in a thread of
  :data:`_SMALL`. An ordinary save starts no process. A company has at most
  :data:`SMALL_PER_ORG` of the :data:`SMALL_CHECKS` threads, so the small apps of one
  company leave a thread for each other one.
* **Large**: one confined child, ``studio_child_worker.py``, checks one app for one
  step and then ends.

**The child** is the mechanism of :mod:`acb_skills.attachment_ocr`
(``_run_blocking``) and of :mod:`acb_skills.child_confine`. There is no second one.
It gets no secret, :data:`MEMORY_BYTES` of address space, :data:`CPU_SECONDS` of CPU
time and a kill after :data:`DEADLINE_S`. On Linux it has no file, no network and no
second process, and with no Landlock it checks nothing (``app_check_unavailable``).
On Windows and macOS, a dev box, the limits do not exist. The child then runs with
the deadline only, and the log says so once, as for an attachment.

**It fails closed.** Only a whole answer with the hash of the whole input is an
answer. Each other end raises :class:`CheckStopped`, and the caller saves nothing.
Nothing here tries again.

**No session is open while a check waits or runs.** The store checks a draft under
its row lock, so a gate cannot run the child there. It raises :class:`NeedsCheck` in
place of that. The exception leaves the session, and :func:`replay` catches it
outside: it runs the child, keeps the outcome and calls the function again. The
second call reads the draft again, takes the lock again and compares the revision
again. It then finds the outcome under the hash of the SAME bytes. A draft that
changed in between has another hash, so the old outcome never counts for it. Each
function that owns a session has :func:`apart`. A large check with no
:func:`replay` around it stops with ``app_check_unavailable``.

**A small check waits with no session open too.** With no thread free for its company,
the gate raises :class:`NeedsTurn`. The session closes, :func:`replay` waits for a
thread, and the second call keeps that thread for all of its small checks. A thread has
no deadline, because nothing can stop it. The weight of :func:`needs_child` bounds the
work of a check: the bytes, and in :func:`join` also the number of files. The other work
in these threads visits each file of one request body once.

**The slots.** At most :data:`MAX_CHILDREN` children run in the process, and at most
:data:`MAX_PER_ORG` for one company. So the children of all companies hold at most
``MAX_CHILDREN * MEMORY_BYTES``. The company is the bound tenant of the session
(R5), never a value of the request, and with no tenant nothing runs. A call waits at
most :data:`SLOT_WAIT_S`, and the first call that may run gets the slot. A call of a
company at its share does not count in that order, so it holds nobody up.

Fences: ``tests/unit/test_studio_child.py`` (the child, the slots, the replay),
``tests/unit/test_studio_checks_off_the_loop.py`` (no check around the gate) and
``tests/unit/test_studio_app_isolation_r8.py`` (two companies).
"""

from __future__ import annotations

import asyncio
import contextvars
import functools
import hashlib
import itertools
import json
import signal
import sys
import threading
import time
from collections.abc import Awaitable, Callable, Collection, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from acb_common import get_logger
from acb_common.db import current_tenant
from acb_common.studio_folder import FolderRefused
from acb_common.studio_manifest import ManifestError

from acb_skills import attachment_ocr, studio_checks

__all__ = [
    "CheckStopped",
    "NeedsCheck",
    "NeedsTurn",
    "apart",
    "diff",
    "files",
    "imports",
    "in_session",
    "join",
    "keep_thread",
    "manifest",
    "publishable",
    "replay",
    "small",
    "structure",
    "tool_files",
]

_log = get_logger("acb_skills.studio_child")

#: The weight above which a check runs in a child: 128 KiB of manifest, 1 MiB of source,
#: or 256 KiB of source for the import check. A child starts in 0.16 s. Measured on Linux
#: (EPYC 7B13, 2026-12-31) with the worst BYTES that I found under the limit: at most 0.3 s
#: for a manifest, 0.1 s for the files and 0.25 s for the imports. Before the placing of
#: the problems was linear, 107 KB with 9,000 bad keys took 58 s. Bytes of text alone do
#: not bound a join: 300,000 empty files weighed 432 and ran here. So a join weighs its
#: whole JSON text, with the paths, and :data:`FILE_WEIGHT` for each file.
CHILD_AT = 1024 * 1024
MANIFEST_WEIGHT = 8
IMPORT_WEIGHT = 4
#: The fixed weight of one file of a folder in :func:`join`, over its bytes as JSON. The
#: join reads each path some times, so an empty file costs time too.
FILE_WEIGHT = 64
#: The address space of one child on Linux. The largest legal app needs 96 to 128 MiB.
MEMORY_BYTES = 320 * 1024 * 1024
#: The CPU seconds of one child on Linux.
CPU_SECONDS = 12
#: A child with no answer after this time is killed.
DEADLINE_S = 20.0
#: The children of the whole process, and of one company.
MAX_CHILDREN = 3
MAX_PER_ORG = 1
#: How long a call waits for a slot, and how many calls of one company wait.
SLOT_WAIT_S = 15.0
MAX_WAITERS_PER_ORG = 4
#: The threads of the small checks of the process, those of one company, and its calls
#: that wait for one.
SMALL_CHECKS = 4
SMALL_PER_ORG = 2
SMALL_WAITERS_PER_ORG = 50
_SLOT_POLL_S = 0.05
#: The most checks of one save or publish, and their time with each wait. The proxy of
#: the page gives up at 60 s.
MAX_ROUNDS = 8
REPLAY_S = 45.0
#: The bytes of one answer: a manifest, and the paths of the files.
MAX_ANSWER_BYTES = 12 * 1024 * 1024
#: The exit code of a child that ran out of memory.
EXIT_MEMORY = 71
#: Landlock for the file system. Seccomp closes the network with no Landlock rule.
LANDLOCK_ABI = 1

_WORKER = Path(__file__).resolve().with_name("studio_child_worker.py")
#: The threads that wait for a child. A slot always has a free one.
_POOL = ThreadPoolExecutor(max_workers=MAX_CHILDREN, thread_name_prefix="studio-child")
#: The threads of the small checks, so that no Studio check takes a thread of the
#: default pool from the other routes.
_SMALL = ThreadPoolExecutor(max_workers=SMALL_CHECKS, thread_name_prefix="studio-check")

#: The answer for each end of a check that says nothing about the app: the code, the
#: status and the sentence. The two 422 are the two ends that the app itself causes.
_STOPS: dict[str, tuple[str, int, str]] = {
    "busy": ("app_check_busy", 503,
             "Studio checks other apps now, so nothing was saved. "
             "Try again in a minute."),
    "timeout": ("app_check_timeout", 503,
                "The check of this app did not end in time, so nothing was saved. Try again in a "
                "minute. If it stops again, make the app smaller."),
    "cpu": ("app_check_too_long", 422,
            "The check of this app takes too long, so nothing was saved. Make the manifest "
            "smaller, or split the app into two apps."),
    "memory": ("app_check_too_large", 422,
               "The check of this app needs too much memory, so nothing was saved. Make the app "
               "smaller, or split it into two apps."),
    "crash": ("app_check_stopped", 503,
              "The check of this app stopped before its end, so nothing was saved. Try again. If "
              "it stops again, tell the support team."),
    "unavailable": ("app_check_unavailable", 503,
                    "Studio cannot check a large app now, so nothing was saved. Try again in a few "
                    "minutes. If it stops again, tell the support team."),
}


class CheckStopped(Exception):
    """No answer about the app, so the caller saves nothing. ``code``, ``status``
    and the sentence come from :data:`_STOPS`. ``retry_after`` is None for an end
    that a second try does not change."""

    def __init__(self, why: str) -> None:
        self.code, self.status, message = _STOPS[why]
        self.why = why
        self.retry_after = "15" if self.status == 503 else None
        super().__init__(message)


@dataclass(frozen=True)
class Job:
    """One check of one large app. ``key`` names its whole input."""

    step: str
    payload: bytes
    key: str


class NeedsCheck(BaseException):
    """A large check that the caller must run outside its session. It is no
    ``Exception``, so no ``except Exception`` between the gate and :func:`replay`
    can take it for a fault, and the session rolls back as for a cancel."""

    def __init__(self, job: Job) -> None:
        super().__init__(job.step)
        self.job = job


class NeedsTurn(BaseException):
    """A small check that finds no free thread. As for :class:`NeedsCheck`, the session
    closes, and :func:`replay` waits outside of it."""


# --- the replay ---------------------------------------------------------------

#: The thread that :func:`replay` holds for the small checks of the call.
_TURN: contextvars.ContextVar[_Held | None] = contextvars.ContextVar(
    "studio_check_turn", default=None)
_LEDGER: contextvars.ContextVar[dict[str, dict[str, Any]] | None] = contextvars.ContextVar(
    "studio_check_outcomes", default=None)


async def replay[T](call: Callable[[], Awaitable[T]], org: str | None) -> T:
    """The answer of *call*, with each large check of it run between two calls.

    *call* opens its own session, and it writes nothing outside of it before its
    last check. *org* is the bound tenant of the session. A nested replay leaves the
    work to the outer one, because the outer one can hold a session open."""
    if _LEDGER.get() is not None:
        return await call()
    outcomes: dict[str, dict[str, Any]] = {}
    token = _LEDGER.set(outcomes)
    ends = time.monotonic() + REPLAY_S
    try:
        for _ in range(MAX_ROUNDS):
            try:
                return await _with_turn(call, org, ends)
            except NeedsCheck as need:
                job = need.job
            outcomes[job.key] = await _run(job, org, ends)
        _log.warning("studio.app_check_rounds", org=org)
        raise CheckStopped("timeout")
    finally:
        _LEDGER.reset(token)


async def _with_turn[T](call: Callable[[], Awaitable[T]], org: str | None, ends: float) -> T:
    """*call*, and once more with a thread of its own when it found none free."""
    try:
        return await call()
    except NeedsTurn:
        pass
    held = await _small_slot(org, ends)
    token = _TURN.set(held)
    try:
        return await call()
    finally:
        _TURN.reset(token)
        held.release_after(held.work)


def apart[**P, T](fn: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
    """*fn* under :func:`replay`, for the company of the bound tenant."""

    @functools.wraps(fn)
    async def run(*args: P.args, **kwargs: P.kwargs) -> T:
        return await replay(lambda: fn(*args, **kwargs), current_tenant())

    return run


async def in_session[T](org: str, write: Callable[[Any], Awaitable[T]]) -> T:
    """*write* in its own ``tenant_session`` of *org*, under :func:`replay`."""
    from acb_common.db import tenant_session  # late, so a test can replace it

    async def once() -> T:
        async with tenant_session(org) as db:
            return await write(db)

    return await replay(once, org)


# --- the slots ----------------------------------------------------------------


class _Slots:
    """The checks that run and the calls that wait, for the whole process: the children,
    or the threads of the small checks. A lock and no event loop holds them, so a second
    loop starts no more of them."""

    def __init__(self, total: int = MAX_CHILDREN, share: int = MAX_PER_ORG,
                 waiters: int = MAX_WAITERS_PER_ORG) -> None:
        self._total, self._share, self._waiters = total, share, waiters
        self._lock = threading.Lock()
        self._numbers = itertools.count()
        self._waiting: dict[int, str] = {}
        self.running: dict[str, int] = {}

    def enter(self, org: str) -> int | None:
        """A place in the queue, or None when enough calls of *org* wait."""
        with self._lock:
            if sum(1 for o in self._waiting.values() if o == org) >= self._waiters:
                return None
            number = next(self._numbers)
            self._waiting[number] = org
            return number

    def take(self, number: int) -> _Held | None:
        """The slot of the call *number*, or None while it waits."""
        with self._lock:
            org = self._waiting[number]
            first = next((n for n, o in self._waiting.items()
                          if self.running.get(o, 0) < self._share), None)
            if first != number or sum(self.running.values()) >= self._total:
                return None
            del self._waiting[number]
            self.running[org] = self.running.get(org, 0) + 1
            return _Held(self, org)

    def leave(self, number: int) -> None:
        with self._lock:
            self._waiting.pop(number, None)

    def give_back(self, org: str) -> None:
        with self._lock:
            left = self.running.get(org, 1) - 1
            if left > 0:
                self.running[org] = left
            else:
                self.running.pop(org, None)


class _Held:
    """One slot, given back once. The thread of the child gives it back, so a call
    that was cancelled keeps the slot until its child is dead."""

    def __init__(self, slots: _Slots, org: str) -> None:
        self._slots, self._org, self._held = slots, org, True
        #: The last work of a small slot, which can go on after a cancel.
        self.work: Future[Any] | None = None

    def release_after(self, work: Future[Any] | None) -> None:
        """Give the slot back when the thread of *work* is free."""
        if work is None:
            self.release()
        else:
            work.add_done_callback(lambda _done: self.release())

    def release(self) -> None:
        if self._held:
            self._held = False
            self._slots.give_back(self._org)


_SLOTS = _Slots()
_SMALL_SLOTS = _Slots(SMALL_CHECKS, SMALL_PER_ORG, SMALL_WAITERS_PER_ORG)


async def _take_slot(org: str | None, until: float) -> _Held:
    if not org:
        _log.error("studio.app_check_no_tenant")  # a gap in the plumbing, never a guess
        raise CheckStopped("unavailable")
    return await _wait_for(_SLOTS, org, until)


async def _small_slot(org: str | None, until: float) -> _Held:
    """A thread for the small checks of *org*. Callers with no tenant share one share."""
    began = time.monotonic()
    try:
        return await _wait_for(_SMALL_SLOTS, org or "", until)
    except CheckStopped as exc:
        ms = round(1000 * (time.monotonic() - began))
        _log.warning("studio.app_check", org=org, step="small", ms=ms, wait_ms=ms, bytes=0,
                     result=exc.why)
        raise


def _free_small_slot(org: str | None) -> _Held | None:
    """The same with no wait, or None."""
    number = _SMALL_SLOTS.enter(org or "")
    if number is None:
        return None
    try:
        return _SMALL_SLOTS.take(number)
    finally:
        _SMALL_SLOTS.leave(number)


async def _wait_for(slots: _Slots, org: str, until: float) -> _Held:
    number = slots.enter(org)
    if number is None:
        raise CheckStopped("busy")
    ends = min(until, time.monotonic() + SLOT_WAIT_S)
    try:
        while (held := slots.take(number)) is None:
            if time.monotonic() >= ends:
                raise CheckStopped("busy")
            await asyncio.sleep(_SLOT_POLL_S)
        return held
    finally:
        slots.leave(number)


# --- the child ----------------------------------------------------------------


class _Answer:
    """The bytes of one child, up to :data:`MAX_ANSWER_BYTES`. ``_run_blocking``
    feeds it, and sets ``timed_out``."""

    def __init__(self) -> None:
        self.raw = bytearray()
        self.flooded = False
        self.timed_out = False

    def feed(self, chunk: bytes) -> bool:
        if not self.flooded:
            self.raw += chunk
            self.flooded = len(self.raw) > MAX_ANSWER_BYTES
        return not self.flooded


def _argv(step: str) -> list[str]:
    """The child's command line. A test replaces it to drive a fake child."""
    return [sys.executable, "-I", str(_WORKER), json.dumps({
        "step": step, "memory_bytes": MEMORY_BYTES, "cpu_seconds": CPU_SECONDS,
        "landlock_abi": LANDLOCK_ABI})]


def _outcome(job: Job, answer: _Answer, code: int | None) -> dict[str, Any] | str:
    """The answer of the child, or why it is none. Only a clean end, a whole line and
    the hash of the whole input make an answer."""
    if answer.timed_out:
        return "timeout"
    if code == EXIT_MEMORY:
        return "memory"
    if code == -getattr(signal, "SIGXCPU", 0) != 0:
        return "cpu"
    if answer.flooded or code != 0 or not answer.raw.endswith(b"\n"):
        return "crash"
    try:
        item = json.loads(bytes(answer.raw).decode("utf-8", "surrogatepass"))
    except (ValueError, RecursionError):
        return "crash"
    if not isinstance(item, dict):
        return "crash"
    if item.get("fault") == "unavailable":
        return "unavailable"
    if item.get("sha") != job.key or set(item) not in ({"sha", "ok"}, {"sha", "refused"}):
        return "crash"
    return item


def _child(job: Job, held: _Held, running: Any, until: float) -> dict[str, Any] | str:
    """Run the child of *job*. It blocks, so it runs on :data:`_POOL`."""
    attachment_ocr._note_unconfined()
    answer: Any = _Answer()
    limit = max(0.0, min(DEADLINE_S, until - time.monotonic()))
    got = attachment_ocr._run_blocking(
        _argv(job.step), job.payload, limit, held, running, answer)  # type: ignore[arg-type]
    if isinstance(got, str):
        return "unavailable"
    code = getattr(running._proc, "returncode", None)
    found = _outcome(job, answer, code)
    if found == "crash":  # no text of the child, because it can hold a part of the app
        _log.warning("studio.app_check_child", step=job.step, code=code,
                     answer_bytes=len(answer.raw), flooded=answer.flooded)
    return found


async def _run(job: Job, org: str | None, until: float) -> dict[str, Any]:
    """The outcome of *job* in a child, after a slot. One log line, with no content."""
    started = time.monotonic()
    waited: float | None = None
    result = "cancelled"
    try:
        held = await _take_slot(org, until)
        waited = time.monotonic() - started
        running = attachment_ocr._Running()
        work = asyncio.get_running_loop().run_in_executor(
            _POOL, _child, job, held, running, until)
        try:
            found = await asyncio.shield(work)
        except asyncio.CancelledError:
            running.cancel()  # the thread then ends, and gives the slot back
            raise
        if isinstance(found, str):
            result = found
            raise CheckStopped(found)
        result = "refused" if "refused" in found else "ok"
        return found
    except CheckStopped as exc:
        result = exc.why
        raise
    finally:
        now = time.monotonic()
        log = _log.info if result in ("ok", "refused", "cancelled") else _log.warning
        log("studio.app_check", org=org, step=job.step, ms=round(1000 * (now - started)),
            wait_ms=round(1000 * (now - started if waited is None else waited)),
            bytes=len(job.payload), result=result)


# --- the gates ----------------------------------------------------------------


def needs_child(manifest_bytes: int, file_bytes: int = 0) -> bool:
    """True when a check of so much text runs in a child."""
    return MANIFEST_WEIGHT * manifest_bytes + file_bytes > CHILD_AT


def _raw(doc: Any) -> bytes:
    return json.dumps(doc, ensure_ascii=False).encode("utf-8", "surrogatepass")


def _job(step: str, params: Mapping[str, Any], *docs: bytes) -> Job:
    head = _raw({"step": step, "params": params, "sizes": [len(d) for d in docs]})
    payload = b"\n".join([head, b"".join(docs)])
    return Job(step, payload, hashlib.sha256(payload).hexdigest())


def _refused(item: Mapping[str, Any]) -> Exception:
    """The refusal of the child as the exception of the check."""
    kind = item.get("kind")
    if kind == "store":
        return studio_checks.PackageStoreError(
            str(item["message"]),
            [ManifestError(path=str(p), message=str(m)) for p, m in item["errors"]])
    if kind == "limit":
        return studio_checks.FilesLimitExceeded(
            size=int(item["size"]), count=int(item["count"]))
    if kind == "folder":
        return FolderRefused(str(item["path"]))
    if kind == "deep":
        return RecursionError("the app is nested too deep")
    return CheckStopped("crash")


def keep_thread() -> None:
    """The first line of a call that does costly work before its last small check. The
    replay then holds a thread for it from the start, so the call never starts again
    after that work to wait for one."""
    if _LEDGER.get() is not None and _TURN.get() is None:
        raise NeedsTurn


async def small[T](work: Callable[[], T]) -> T:
    """The answer of *work*, a check of bounded size, in a thread of the company.

    With no :func:`replay` around it, the caller can hold a session. Such a caller is a
    system package of the CRM, which is always small. It takes no share, and it waits only
    until one of the threads is free."""
    held = _TURN.get()
    if held is not None:  # the thread is of this call, and the replay gives it back
        held.work = _SMALL.submit(work)
        return await asyncio.wrap_future(held.work)
    if _LEDGER.get() is None:
        return await asyncio.wrap_future(_SMALL.submit(work))
    held = _free_small_slot(current_tenant())
    if held is None:
        raise NeedsTurn
    done = _SMALL.submit(work)
    held.release_after(done)
    return await asyncio.wrap_future(done)


async def _gate[T](build: Callable[[], Job | None], check: Callable[[], T],
                   read: Callable[[Any], T]) -> T:
    """The one path of each gate. *build* gives the job of a large app, or None, and
    then *check* runs in the same thread. *read* turns the answer of a child into the
    answer of *check*."""

    def first() -> tuple[Job | None, Any]:
        job = build()
        return job, check() if job is None else None

    job, found = await small(first)
    if job is None:
        return found
    outcomes = _LEDGER.get()
    if outcomes is None:
        # Fail closed: this caller can hold a session, and nothing here can tell.
        _log.error("studio.app_check_no_replay", step=job.step)
        raise CheckStopped("unavailable")
    item = outcomes.get(job.key)
    if item is None:
        raise NeedsCheck(job)
    if "refused" in item:
        raise _refused(item["refused"])
    return await small(lambda: read(item["ok"]))


def _targets(held: Collection[tuple[str, str, str]]) -> list[list[str]]:
    return sorted(list(h) for h in held)


def _own_id(package_id: str | None, text: str) -> str | None:
    """*package_id* when *text* names it. A2 reads it only to find an export of the
    app itself, so an app that does not name it has the same answer with none. A new
    package gets a new id in each round, and the outcome must still count."""
    return package_id if package_id and package_id.lower() in text.lower() else None


def _manifest_job(encoded: str, held: Collection[tuple[str, str, str]],
                  package_id: str | None) -> Job | None:
    raw = encoded.encode("utf-8", "surrogatepass")
    if not needs_child(len(raw)):
        return None
    return _job("manifest", {"held": _targets(held),
                             "package_id": _own_id(package_id, encoded)}, raw)


def _text(doc: Any) -> str:
    """The JSON text of *doc*, or "" for a value that is no JSON object. The check
    then refuses it in the thread, with its own words."""
    try:
        return json.dumps(doc, ensure_ascii=False) if isinstance(doc, Mapping) else ""
    except (TypeError, ValueError):
        return ""


async def manifest(doc: Any, *, held: Collection[tuple[str, str, str]] = (),
                   package_id: str | None = None) -> str:
    """The gate of ``studio_checks.check_manifest``. Answers the JSON text."""
    text = ""

    def build() -> Job | None:
        nonlocal text
        text = _text(doc)
        return _manifest_job(text, held, package_id)

    return await _gate(
        build, lambda: studio_checks.check_manifest(doc, held=held, package_id=package_id),
        lambda _ok: text)


async def publishable(doc: dict[str, Any], catalog: Mapping[str, str], package_id: str, *,
                      old_views: bool = False) -> str:
    """The gate of ``studio_checks._check_publishable``. Answers the JSON text."""
    text = ""

    def build() -> Job | None:
        nonlocal text
        text = _text(doc)
        raw = text.encode("utf-8", "surrogatepass")
        if not needs_child(len(raw)):
            return None
        return _job("publishable", {
            "catalog": dict(catalog), "package_id": _own_id(package_id, text),
            "old_views": old_views}, raw)

    return await _gate(
        build, lambda: studio_checks._check_publishable(doc, catalog, package_id,
                                                        old_views=old_views),
        lambda _ok: text)


async def structure(doc: Any, catalog: Mapping[str, str] | None,
                    held: Collection[tuple[str, str, str]]) -> list[ManifestError]:
    """The gate of ``validate_manifest`` for a chat tool: each refusal of *doc*."""

    def build() -> Job | None:
        raw = _text(doc).encode("utf-8", "surrogatepass")
        if not needs_child(len(raw)):
            return None
        return _job("structure", {"catalog": None if catalog is None else dict(catalog),
                                  "held": _targets(held)}, raw)

    return await _gate(
        build, lambda: studio_checks.validate_manifest(doc, catalog=catalog, held=held),
        lambda ok: [ManifestError(path=str(p), message=str(m)) for p, m in ok])


async def _file_map(step: str, check: Callable[[object], tuple[str, str]],
                    doc: object) -> tuple[str, str]:
    text = ""

    def build() -> Job | None:
        nonlocal text
        text = _text(doc)
        raw = text.encode("utf-8", "surrogatepass")
        return _job(step, {}, raw) if needs_child(0, len(raw)) else None

    return await _gate(build, lambda: check(doc), lambda ok: (text, str(ok)))


async def files(doc: object) -> tuple[str, str]:
    """The gate of ``studio_checks.check_draft_files``: the text and its hash."""
    return await _file_map("files", studio_checks.check_draft_files, doc)


async def tool_files(doc: object) -> tuple[str, str]:
    """The gate of ``studio_checks.check_files``, for the files of a stored tool."""
    return await _file_map("tool_files", studio_checks.check_files, doc)


async def diff(before: dict[str, Any] | None, after: dict[str, Any], seq: int | None, *,
               before_files: Mapping[str, str] | None,
               after_files: Mapping[str, str] | None) -> str:
    """The gate of ``studio_checks.revision_diff``. Only a part that changed goes to
    the child, because the diff names no other part."""
    if before is None:
        return ""
    old, new = before_files or {}, after_files or {}
    paths = [p for p in {**old, **new} if old.get(p) != new.get(p)]
    was, now = {p: old[p] for p in paths if p in old}, {p: new[p] for p in paths if p in new}

    def build() -> Job | None:
        same = studio_checks._same_json(before, after)
        docs = [_raw({} if same else before), _raw({} if same else after), _raw(was), _raw(now)]
        if not needs_child(sum(len(d) for d in docs)):
            return None
        return _job("diff", {"seq": seq}, *docs)

    return await _gate(
        build, lambda: studio_checks.revision_diff(before, after, seq, before_files=was,
                                                   after_files=now),
        lambda ok: str(ok))


async def imports(doc: Mapping[str, str], check: Callable[..., list[dict[str, Any]]], *,
                  code_first: bool, maps: bool) -> list[dict[str, Any]]:
    """The gate of ``screen_imports.screen_import_problems``. The gateway owns the
    check, so it gives the function *check* for a small app."""

    def build() -> Job | None:
        raw = _raw(dict(doc))
        if not needs_child(0, IMPORT_WEIGHT * len(raw)):
            return None
        return _job("imports", {"code_first": code_first, "maps": maps}, raw)

    return await _gate(build, lambda: check(doc, code_first=code_first, maps=maps), list)


async def join(folder: Mapping[str, str], *, name: str | None = None,
               stored: Mapping[str, str] | None = None, keep_id: str | None = None,
               ) -> tuple[dict[str, Any] | None, dict[str, str], list[dict[str, Any]],
                          dict[str, Any]]:
    """The gate of ``studio_checks.join_checked``. *stored* is the stored file map.

    A join of a large folder ran the checks of the manifest and of the files. So its
    outcome also answers those two gates, and the save starts no second child for them."""
    known: Mapping[str, str] | None = None

    def build() -> Job | None:
        nonlocal known
        known = None if stored is None else studio_checks.shas(stored)
        # The bytes of the JSON text, as in the gate of the files: they hold the paths too.
        raw = _raw(dict(folder))
        whole = len(raw) + FILE_WEIGHT * len(folder)
        # A part of the manifest is JSON or SKILL.md. Each other file is source.
        if not needs_child(0, whole) and not needs_child(sum(
                len(t.encode("utf-8", "surrogatepass")) for p, t in folder.items() if str(p).endswith((".json", ".md"))), whole):
            return None
        return _job("join", {"name": name, "stored": known, "keep_id": keep_id}, raw)

    def read(ok: Any) -> tuple[dict[str, Any] | None, dict[str, str], list[dict[str, Any]],
                               dict[str, Any]]:
        files = {str(p): folder[f] for p, f in ok["files"]}
        doc = ok["manifest"]
        if doc is not None and outcomes is not None:
            job = _manifest_job(_text(doc), studio_checks.held_targets(doc), None)
            if job is not None:
                outcomes.setdefault(job.key, {"ok": None})
            if ok["files_sha"] is not None:
                outcomes.setdefault(_job("files", {}, _raw(files)).key, {"ok": ok["files_sha"]})
        return doc, files, list(ok["problems"]), dict(ok["record"])

    outcomes = _LEDGER.get()
    return await _gate(
        build, lambda: studio_checks.join_checked(folder, name=name, stored=known,
                                                  keep_id=keep_id), read)
