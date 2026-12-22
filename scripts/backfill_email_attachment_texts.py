#!/usr/bin/env python3
"""Store the text of the files of older mail, one time (WS-MIQ MIQ-3, task 5657).

Spec: ``project-docs/specs/mail_intelligence.md`` §5.2. The job of MIQ-2 reads
the files of the mail of the last 24 hours. This script reads all other mail:
history, older mail and mail with no date, newest first. It leaves out Junk,
Trash, Drafts and a paused mailbox. It writes through the one writer,
``attachment_texts.store_file``, so the caps and the tries are those of the job.

    uv run python scripts/backfill_email_attachment_texts.py --estimate --org <uuid>
    uv run python scripts/backfill_email_attachment_texts.py --org <uuid> --max-files 100
    uv run python scripts/backfill_email_attachment_texts.py --org <uuid> --account <uuid> --max-files 9000

**The gate.** A run needs ``EMAIL_ATTACHMENT_TEXT_ORGS`` to hold each org, and
``ATTACHMENT_OCR`` on or ``--without-ocr``, because a scan that is read with no
OCR is not read again. Else it exits with 2 and fetches nothing. ``--estimate``
needs no flag. It reads rows only: the files, their bytes and the SHORTEST time.

**The budgets.**

* One mailbox at a time, and at most 30 files a minute: each fetch starts 2
  seconds or more after the one before. The first one waits too, so a restart
  gives no burst. A file that needs no fetch costs nothing.
* One run on a box. A lock on one file refuses a second run with exit 2, and the
  kernel frees it when the process ends. The lock covers ONE box only.
* One database session at a time, and none across a fetch or a parse. Before
  each step it waits while the database refuses a connect. ⚠️ It sees its own
  pool only, never the pool of the gateway.
* ``--max-files`` is the cap on the fetches of the whole run, 20 or more.

**The stop and the resume.** Each file has its own commit, so it is safe to end
the process at any time, and the next run goes on from the rows. A row that is
``done`` or ``skipped`` is never read again, and a ``failed`` one gets one try
in a run. ⚠️ The settings are read at the start, so a flag that goes off does not
reach a run. **End the process to stop it.** Choose ``--max-files`` so that a run
ends between two releases: a full pass takes 14 hours or more.

**A Stop of the mail history** ends the pass for that mailbox before the next
fetch, and it keeps the rows. A mailbox whose history a Stop (or the storage
limit) cut before the run is left out, unless you pass ``--after-stop``.

**A file that never reads must not block the older mail.** After a fault of a
file (a 5xx, a timeout, a 403), the pass leaves the mail of that file for this
run and goes on. The next file that the provider gives proves that the mailbox
answers. So the file that waited is the fault, and it gets a ``failed`` row with
one try. After 5 mails with a fault in a row, and at the end, the pass asks for
that proof itself: it reads at most 3 files that it read before, then at most 3
due files from any place in the mailbox. With no proof it is an outage: no row,
no try, and the mailbox ends with ``faults``. The probes count in
``--max-files``, so the script refuses a cap below 20.

**What ends a mailbox early:** its storage limit, a sign-in or a rate limit that
stays after three waits, an outage, and a member who pauses the mailbox. The
exit code is 1 for each, except the storage limit. A last line says when files
met a fault. ⚠️ Wait some hours before the next run then. Three runs in one fault
of the provider can make a good file final.

⚠️ It can fetch a file twice in one case: the job of new mail has a file open
when its mail passes 24 hours. The first row stays.

It prints ids, counts and rates only, never a name, an address, a text or the
text of an error. Report the counts in the same message as the run (CLAUDE.md
§3a rule 2). Fence: ``tests/unit/test_email_attachment_backfill_r8.py`` (R8).
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import sys
import time
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

# ⚠️ The two of `noqa` load now, not at the first file. A release that lands
# during a run must not mix two versions of the code.
import acb_skills.attachment_tools  # noqa: F401
import gateway.routes.email.automation.insights_job  # noqa: F401
from acb_common import db_busy
from acb_common.db import (
    bind_tenant,
    mark_background,
    release_background,
    release_tenant,
    wait_for_quiet_pool,
)
from acb_common.email_attachment_text_flag import email_attachment_text_on
from acb_skills import attachment_ocr
from email_ingestion import storage
from email_ingestion.import_window import history_cut_sql
from gateway.db import tenant_session
from gateway.routes.email.transport import attachment_texts as texts
from sqlalchemy import text

#: The budget of §5.2 for each mailbox, and the seconds between two fetches.
FILES_A_MINUTE = 30
SPACING_S = 60.0 / FILES_A_MINUTE
#: The files of one page.
PAGE = 50
#: A full meter of the mailbox runs after this many stored texts.
METER_EVERY = 100
#: The waits after a sign-in fault, a rate limit or a busy reader. One more ends
#: the mailbox.
BACKOFF_S = (30.0, 60.0, 120.0)
#: The mails with a fault, with no file between them that the provider gave,
#: after which the pass asks if the mailbox answers at all.
MAX_FAULTS = 5
#: The files of each kind that this question reads at most.
PROBES = 3
#: The least ``--max-files``. The faults and the probes take 11 of a run, so a
#: smaller cap could end on the same bad files each time.
MIN_FILES = 20
#: The longest wait for a quiet database, before a mailbox ends.
QUIET_WAIT_S = 300.0
LOCK_PATH = "/tmp/metorite-email-attachment-texts.lock"

#: The words of an end that is no fault.
_CLEAN = frozenset({"done", "stopped", "max_files", "at_limit"})

_MAILBOXES_SQL = text(
    f"SELECT a.id, a.provider, a.sync_enabled, {history_cut_sql('a')} AS cut "
    "FROM email_accounts a WHERE CAST(:account AS uuid) IS NULL "
    "OR a.id = CAST(:account AS uuid) ORDER BY a.created_at, a.id")

#: The clock and the sleep of the budget. Tests replace them.
_clock = time.monotonic
_sleep = asyncio.sleep


class _End(Exception):
    """The mailbox ends early. Its text is one word."""


class _NoMailbox(Exception):
    """``--account`` names no mailbox of the orgs."""


@dataclass(frozen=True)
class _Waited:
    """A file that a fault kept, or with no *file* each file of its mail."""

    mail: str
    file: str | None
    word: str


@dataclass
class _Run:
    """What the whole run holds: its cap, its pace and its rates."""

    max_files: int
    starts: int = 0
    last: float = field(default_factory=lambda: _clock())
    #: ``provider`` → the files that gave bytes, those bytes, and the time.
    rates: dict[str, Counter[str]] = field(default_factory=dict)

    async def wait_for_turn(self) -> None:
        """Wait until the next fetch may start. No session is open."""
        while (left := self.last + SPACING_S - _clock()) > 0:
            await _sleep(left)

    def count_start(self) -> None:
        self.last = _clock()
        self.starts += 1


def _state(box: Any, after_stop: bool) -> str:
    if not box.sync_enabled:
        return "paused"
    return "cut" if box.cut and not after_stop else "ready"


def _line(counts: dict[str, Any]) -> str:
    return " ".join(f"{name}={value}" for name, value in counts.items())


async def _ask(org: str, read: Callable[..., Awaitable[Any]], *args: Any, **kw: Any) -> Any:
    """One step in a session of its own, when the database has room for it."""
    for _ in range(MAX_FAULTS):
        if await wait_for_quiet_pool(QUIET_WAIT_S) is not None:
            break
        try:
            async with tenant_session(org) as db:
                return await read(db, *args, **kw)
        except Exception as exc:
            if not db_busy.is_db_unavailable(exc):
                raise
            db_busy.mark()  # the next wait then holds off
    raise _End("database_busy")


async def _mailboxes(org: str, account: str | None) -> list[Any]:
    async def _read(db: Any) -> list[Any]:
        return list((await db.execute(_MAILBOXES_SQL, {"account": account})).fetchall())

    return await _ask(org, _read)


async def _each_mailbox(orgs: list[str], account: str | None) -> list[tuple[str, Any]]:
    """The mailboxes of the orgs, with their org. An *account* must match one."""
    found = [(org, box) for org in orgs for box in await _mailboxes(org, account)]
    if account and not found:
        raise _NoMailbox
    return found


# ── The estimate ────────────────────────────────────────────────────────────


async def _estimate(orgs: list[str], account: str | None, after_stop: bool) -> Counter[str]:
    """The counts of the mailboxes that a run would read. It fetches nothing."""
    total: Counter[str] = Counter(files=0, fetch=0, bytes=0, unknown=0)
    for org, box in await _each_mailbox(orgs, account):
        got = await _ask(org, texts.count_older, str(box.id))
        state = _state(box, after_stop)
        print(f"{box.id}: provider={box.provider} state={state} " + _line(_shown(got)),
              flush=True)
        if state == "ready":
            total.update(got)
    return total


def _shown(got: Counter[str]) -> dict[str, Any]:
    """The counts of an estimate, with the shortest hours of its fetches."""
    return {**{name: got[name] for name in ("files", "fetch", "bytes", "unknown")},
            "shortest_hours": round(got["fetch"] / FILES_A_MINUTE / 60, 1)}


# ── The run ─────────────────────────────────────────────────────────────────


class _Mailbox:
    """The pass over one mailbox. :meth:`read` ends, or raises :class:`_End`."""

    def __init__(self, org: str, box: Any, run: _Run, counts: Counter[str]) -> None:
        self.org, self.run, self.counts = org, run, counts
        self.account, self.provider = str(box.id), str(box.provider)
        #: True only for a mailbox that was cut before the run, with
        #: ``--after-stop``. When the history is open again, a new Stop counts.
        self.past_stop = bool(box.cut)
        #: The files with no final row after their one try of this run, and the
        #: mails with a fault.
        self.leave: set[str] = set()
        self.leave_mails: set[str] = set()
        #: What waits for the proof that the mailbox answers.
        self.waited: list[_Waited] = []
        self.faults = self.waits = 0

    async def read(self) -> None:
        await self._meter()
        while rows := await _ask(
                self.org, texts.older_files, self.account, limit=PAGE,
                leave=self.leave, leave_mails=self.leave_mails):
            for row in rows:
                if not self._left(row):
                    await self._file(row)
        for box in await _mailboxes(self.org, self.account):
            if not box.sync_enabled:  # a paused mailbox has no due file
                raise _End("paused")
        if self.waits:  # the last files met it too, so the mailbox is not done
            raise _End("provider_refused")
        if self.waited:
            await self._prove()

    def _left(self, row: Any) -> bool:
        return str(row.id) in self.leave or str(row.message_id) in self.leave_mails

    async def _meter(self) -> None:
        """Measure the mailbox. Only the sync cycle does it for the writer."""
        if storage.at_limit(await _ask(
                self.org, storage.measure_stored_bytes, self.account)):
            raise _End("at_limit")

    async def _file(self, row: Any) -> None:
        word = await self._try(row)
        if self.faults >= MAX_FAULTS:
            await self._prove()
        if word == "done" and self.counts["done"] % METER_EVERY == 0:
            print(f"{self.account}: " + _line(dict(self.counts)), flush=True)
            await self._meter()

    async def _try(self, row: Any) -> str:
        """The one try of a file in this run. The answer is its word."""
        fetch = texts.needs_fetch(row)
        if fetch:
            await self._turn()
        if not await self._still_due(row):
            word = "left"
        else:
            if fetch:
                self.run.count_start()
            word = await self._store(row)
        self.counts[word] += 1
        if word not in ("done", "skipped"):
            self.leave.add(str(row.id))
        if word == "at_limit":
            raise _End(word)
        return word

    async def _turn(self) -> None:
        if self.run.starts >= self.run.max_files:
            raise _End("max_files")
        await self.run.wait_for_turn()

    async def _still_due(self, row: Any) -> bool:
        """The check just before the read. A Stop or a pause ends the mailbox."""
        state = await _ask(self.org, texts.check_older, str(row.id))
        if state is None:
            return False
        if state.cut and not self.past_stop:
            raise _End("stopped")
        self.past_stop = state.cut
        if not state.syncs:
            raise _End("paused")
        return bool(state.due)

    async def _store(self, row: Any) -> str:
        """Read and write one file. The answer is the word that counts it."""
        try:
            got = await texts.store_file(row, texts.RUN_BUDGET_S, whole=True)
        except texts.FileWaits as wait:
            if wait.stop and not wait.maybe_file:
                await self._back_off()
            else:
                self._wait(row, wait.word, whole_mail=wait.whole_mail)
            return "waits"
        except Exception as exc:
            word = type(exc).__name__
            # The class only: the text of a SQL error can hold the text of a file.
            print(f"{self.account}: error={word}", flush=True)
            if db_busy.is_db_unavailable(exc) or texts.no_connection(exc):
                db_busy.mark()
                self.faults += 1  # ours, so no file pays for it
            else:
                self._wait(row, word)
            return "errors"
        assert got is not None  # ``whole`` gives a row for a slow file
        if got.fetched_bytes:
            self.run.rates.setdefault(self.provider, Counter()).update(
                files=1, bytes=got.fetched_bytes, ms=round(got.fetch_s * 1000))
        if got.live:
            await self._answers()
        return got.word

    def _wait(self, row: Any, word: str, *, whole_mail: bool = False) -> None:
        """Leave the mail of *row* for this run, until a proof."""
        self.faults += 1
        mail = str(row.message_id)
        self.leave_mails.add(mail)
        self.waited.append(_Waited(mail, None if whole_mail else str(row.id), word))

    async def _answers(self) -> None:
        """The provider gave a file, so each file that waited is the fault."""
        self.faults = self.waits = 0
        while self.waited:
            one = self.waited[-1]
            await _ask(self.org, texts.charge_try, one.mail, one.file, one.word)
            self.waited.pop()

    async def _prove(self) -> None:
        """Ask if the mailbox answers. It ends the mailbox when nothing reads."""
        done, due = await _ask(
            self.org, texts.probe_files, self.account, limit=PROBES,
            leave=self.leave, leave_mails=self.leave_mails)
        for row in done:
            await self._turn()
            await self._still_due(row)  # a Stop or a pause ends it here too
            self.run.count_start()
            if await texts.provider_answers(row):
                await self._answers()
                return
        for row in due:
            await self._try(row)
            if not self.faults:
                return
        raise _End("faults")

    async def _back_off(self) -> None:
        """Sleep after a fault that the next file would meet too."""
        if self.waits >= len(BACKOFF_S):
            self.counts["waits"] += 1
            raise _End("provider_refused")
        await _sleep(BACKOFF_S[self.waits])
        self.waits += 1


async def _run(
    orgs: list[str], *, account: str | None, max_files: int, after_stop: bool,
) -> tuple[Counter[str], bool]:
    """The counts of the run, and True when no mailbox ended with a fault."""
    run, total, clean = _Run(max_files), Counter[str](), True
    for org, box in await _each_mailbox(orgs, account):
        token, mark = bind_tenant(org), mark_background()
        try:
            counts: Counter[str] = Counter()
            ended = _state(box, after_stop)
            if ended == "ready":
                try:
                    await _Mailbox(org, box, run, counts).read()
                    ended = "done"
                except _End as end:
                    ended = str(end)
                except Exception as exc:
                    ended = type(exc).__name__
                clean = clean and ended in _CLEAN
            print(f"{box.id}: ended={ended} " + _line(dict(counts)), flush=True)
            total.update(counts)
        finally:
            release_background(mark)
            release_tenant(token)
    for provider, rate in sorted(run.rates.items()):
        a_minute = round(rate["files"] / rate["ms"] * 60_000, 1) if rate["ms"] else "unknown"
        print(f"rate: provider={provider} files={rate['files']} bytes={rate['bytes']} "
              f"fetch_seconds={rate['ms'] / 1000:.1f} files_a_minute={a_minute}", flush=True)
    total["fetches"] = run.starts
    return total, clean


@contextlib.contextmanager
def _only_run() -> Iterator[bool]:
    """Hold the lock of the box. False when another run holds it."""
    import fcntl  # Linux only, as the box is

    with open(LOCK_PATH, "a", encoding="utf-8") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


def _uuid(value: str) -> str:
    return str(uuid.UUID(value))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", action="append", type=_uuid, required=True,
                    help="an organization id (repeat)")
    ap.add_argument("--account", type=_uuid, default=None, help="one mailbox only")
    ap.add_argument("--max-files", type=int, default=None,
                    help=f"the cap on the fetches of the whole run, {MIN_FILES} or more "
                         "(required for a run)")
    ap.add_argument("--estimate", action="store_true", help="count only, fetch nothing")
    ap.add_argument("--after-stop", action="store_true",
                    help="also read a mailbox whose history a Stop cut before this run")
    ap.add_argument("--without-ocr", action="store_true",
                    help="run while ATTACHMENT_OCR is off. A scan is then skipped for good")
    args = ap.parse_args(argv)
    orgs = list(dict.fromkeys(args.org))
    ocr = attachment_ocr.ocr_enabled()
    print(f"ATTACHMENT_OCR is {'on' if ocr else 'off'}.")
    try:
        if args.estimate:
            total = asyncio.run(_estimate(orgs, args.account, args.after_stop))
            print("total: " + _line(_shown(total)))
            return 0
        if args.max_files is None or args.max_files < MIN_FILES:
            print(f"Refused: a run needs --max-files N, {MIN_FILES} or more. "
                  "Run --estimate first. Nothing ran.")
            return 2
        closed = [org for org in orgs if not email_attachment_text_on(org)]
        if closed:
            print(f"Refused: EMAIL_ATTACHMENT_TEXT_ORGS does not hold {len(closed)} "
                  "of the orgs. Nothing ran.")
            return 2
        if not ocr and not args.without_ocr:
            print("Refused: ATTACHMENT_OCR is off, and a scan would be skipped for good. "
                  "Pass --without-ocr to run. Nothing ran.")
            return 2
        with _only_run() as alone:
            if not alone:
                print("Refused: another run is active on this box. Nothing ran.")
                return 2
            counts, clean = asyncio.run(_run(
                orgs, account=args.account, max_files=args.max_files,
                after_stop=args.after_stop))
    except KeyboardInterrupt:
        print("Stopped. The next run goes on from the stored rows.")
        return 130
    except _NoMailbox:
        print("Refused: no mailbox of the orgs matches --account. Nothing ran.")
        return 2
    except Exception as exc:  # never the text of an error, see the docstring
        print(f"Failed: {type(exc).__name__}")
        return 1
    print("total: " + _line(dict(counts)))
    if not_read := counts["waits"] + counts["errors"]:
        print(f"Not complete: {not_read} files met a fault. Wait some hours, then "
              "run the command again. Three runs in one provider fault can make a "
              "good file final.")
    return 0 if clean else 1


if __name__ == "__main__":
    sys.exit(main())
