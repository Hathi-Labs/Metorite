"""R8 — WS-MIQ MIQ-3 (task 5657): the one-time pass over the files of older mail.

Spec: ``project-docs/specs/mail_intelligence.md`` §5.2 and §9.2. The script
``scripts/backfill_email_attachment_texts.py`` runs against a REAL Postgres, as
a role with no BYPASSRLS. The mail provider is a fake, and the clock of the
fetch budget is a fake too, so no test waits for it. The text parse is a stub,
because ``test_email_attachment_texts_r8.py`` runs the real one.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``::

    eval "$(METORITE_SCRATCH_SLOT=18 bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_attachment_backfill_r8.py -p no:xdist -v -rs
"""
from __future__ import annotations

import asyncio
import importlib.util
import re
import subprocess
import sys
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from acb_common import db as shared
from acb_common import db_busy
from acb_common.tenant_redis import organization_scope
from acb_skills import attachment_ocr, attachment_tools
from acb_skills.attachment_text import Extracted
from email_ingestion import scheduler, storage
from email_ingestion.import_window import history_cut_sql
from email_ingestion.providers.base import ProviderFileRefused
from fastapi import HTTPException
from gateway.routes.email.transport import attachment_texts as job
from gateway.routes.email.transport import imap_files, import_history
from sqlalchemy import event

from tests.unit import _miq_mail_files as h
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_keep_separate import _assert_non_priv
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "backfill_email_attachment_texts.py"
DAY = timedelta(days=1)


def _load() -> Any:
    spec = importlib.util.spec_from_file_location("backfill_email_attachment_texts", _SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


bf = _load()


class Clock:
    """The clock and the sleep of the budget. A sleep moves the clock."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


class Pool:
    """The connections of the REAL engine: open now, the peak, and all."""

    def __init__(self) -> None:
        self.out = self.peak = self.total = 0
        engine = shared.get_engine().sync_engine
        event.listen(engine, "checkout", self._out)
        event.listen(engine, "checkin", self._in)

    def _out(self, *_a: Any) -> None:
        self.out += 1
        self.total += 1
        self.peak = max(self.peak, self.out)

    def _in(self, *_a: Any) -> None:
        self.out -= 1


@pytest.fixture
def box(promoted, app_engine, monkeypatch, tmp_path):  # noqa: F811 — fixtures
    """One member with one Outlook mailbox, the flag on and OCR on."""
    _assert_non_priv(app_engine)
    p = promoted
    h.wipe(p)
    h.switches(monkeypatch)
    monkeypatch.setattr(attachment_ocr, "ocr_enabled", lambda: True)
    clock = Clock()
    monkeypatch.setattr(bf, "_clock", clock)
    monkeypatch.setattr(bf, "_sleep", clock.sleep)
    monkeypatch.setattr(bf, "LOCK_PATH", str(tmp_path / "run.lock"))
    _parse_gives(monkeypatch)
    db_busy.reset()
    try:
        yield SimpleNamespace(p=p, org=p.org_a, clock=clock, aid=_account(p, p.org_a))
    finally:
        db_busy.reset()
        h.wipe(p)


def _account(p: Any, org: str, **kw: Any) -> str:
    return h.account(p, org, f"mia-{uuid.uuid4().hex[:8]}{h.SUFFIX}", **kw)


def _parse_gives(monkeypatch: Any, answer: Any = None) -> None:
    """The parse gives the bytes as text, or *answer*."""
    async def _parse(data: bytes, _suffix: str, **_kw: Any) -> Any:
        return answer or Extracted(text=data.decode(), kind="txt", unit="page", read=1,
                                   total=1, stopped=False, ocr=False)

    monkeypatch.setattr(attachment_tools, "parse_bounded", _parse)


def _file(w: Any, pid: str, *, age: timedelta | None = 2 * DAY, aid: str | None = None,
          org: str | None = None, folder: str = "inbox", name: str = "a.txt",
          mime: str = "text/plain", **kw: Any) -> str:
    mid = h.mail(w.p, org or w.org, aid or w.aid, age=age, folder=folder)
    return h.attach(w.p, org or w.org, mid, name, mime=mime, pid=pid, **kw)


def _files(w: Any, monkeypatch: Any, count: int, **kw: Any) -> tuple[list[str], h.Mailbox]:
    """*count* mails with one file each. The newest one is ``f0``."""
    ids = [_file(w, f"f{n}", age=2 * DAY + timedelta(hours=n), **kw) for n in range(count)]
    return ids, h.mailbox(monkeypatch, **{f"f{n}": b"words %d" % n for n in range(count)})


def _put(w: Any, att: str, **cols: Any) -> None:
    row = {"status": "done", "text": None, "reason": None, "error_class": None,
           "tries": 0, **cols}
    h.seed(w.p, "INSERT INTO email_attachment_texts (organization_id, account_id, "
           "message_id, attachment_id, status, text, reason, error_class, tries) "
           "SELECT ea.organization_id, em.account_id, em.id, ea.id, :status, :text, "
           ":reason, :error_class, :tries FROM email_attachments ea JOIN email_messages em "
           "ON em.id = ea.message_id WHERE ea.id = CAST(:f AS uuid)", f=att, **row)


def _on_fetch(got: h.Mailbox, act: Any) -> None:
    """Run ``act(n)`` inside fetch number *n*, from 1."""
    real = got.save_attachment

    async def _save(*a: Any, **kw: Any) -> int:
        size = await real(*a, **kw)
        await asyncio.to_thread(act, len(got.calls))
        return size

    got.save_attachment = _save  # type: ignore[method-assign]


def _scope(w: Any) -> Any:
    """The engine of the test, with NO bound tenant: the script binds its own."""
    return tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False))


async def _go(w: Any, *, files: int = 1000, after_stop: bool = False, org: str | None = None,
              account: str | None = "") -> tuple[Any, bool]:
    async with _scope(w):
        return await bf._run([org or w.org], account=w.aid if account == "" else account,
                             max_files=files, after_stop=after_stop)


def _status(w: Any, *ids: str) -> list[str | None]:
    found = [h.text_row(w.p, att) for att in ids]
    return [row.status if row is not None else None for row in found]


def _http(status: int) -> httpx.HTTPStatusError:
    req = httpx.Request("GET", "https://mail.example/file")
    return httpx.HTTPStatusError("no", request=req, response=httpx.Response(status, request=req))


def _wrapped(status: int) -> Exception:
    """The error of a provider library, with the status in its cause."""
    exc = RuntimeError("the read failed")
    exc.__cause__ = _http(status)
    return exc


# ── 1. The resume ───────────────────────────────────────────────────────────


class _Killed(BaseException):
    """The process ends. No code of the script catches it."""


async def test_r8_a_stopped_pass_resumes_with_no_file_twice(box, monkeypatch) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 6)
    counts, clean = await _go(w, files=2)  # the cap
    assert (counts["done"], counts["fetches"], clean) == (2, 2, True)
    assert _status(w, *ids) == ["done", "done", None, None, None, None], "newest first"

    real, calls = got.authenticate, []

    async def _dies() -> bool:
        calls.append(1)
        if len(calls) == 2:
            raise _Killed
        return await real()

    monkeypatch.setattr(got, "authenticate", _dies)
    with pytest.raises(_Killed):
        await _go(w)
    monkeypatch.setattr(got, "authenticate", real)
    got.signed_in = False
    assert (await _go(w))[1] is False  # a refused sign-in
    got.signed_in = True
    counts, clean = await _go(w)
    assert (counts["done"], clean) == (3, True)
    assert got.calls == [f"f{n}" for n in range(6)], "each file once"
    assert (await _go(w))[0]["fetches"] == 0


# ── 2 and 3. The selection ──────────────────────────────────────────────────


async def test_r8_the_pass_reads_each_older_mail(box, monkeypatch) -> None:
    w = box
    w.aid = _account(w.p, w.org, history=True)
    h.seed(w.p, "UPDATE email_accounts SET history_before = now() - interval '30 minutes' "
           "WHERE id = CAST(:a AS uuid)", a=w.aid)
    want = {"history": timedelta(hours=1), "older": 2 * DAY, "no_date": None}
    for pid, age in want.items():
        _file(w, pid, age=age)
    _file(w, "sent", folder="sent")
    _file(w, "new", age=timedelta(minutes=5))
    got = h.mailbox(monkeypatch, **dict.fromkeys([*want, "sent", "new"], b"words"))
    counts, _clean = await _go(w)
    assert sorted(got.calls) == sorted([*want, "sent"])
    assert got.calls[-1] == "no_date" and counts["done"] == 4


async def test_r8_the_pass_leaves_out_the_rest(box, monkeypatch) -> None:
    w = box
    got = h.mailbox(monkeypatch, retry=b"words")
    _file(w, "new", age=timedelta(hours=23))
    for folder in ("Junk", "spam", "trash", "Deleted", "DRAFTS", "draft"):
        _file(w, folder, folder=folder)
    _put(w, _file(w, "done"), text="words")
    _put(w, _file(w, "skipped"), status="skipped", reason="scan_ocr_off")
    _put(w, _file(w, "spent"), status="failed", error_class="slow", tries=job.MAX_TRIES)
    retry = _file(w, "retry")
    _put(w, retry, status="failed", error_class="slow", tries=1)
    paused = _account(w.p, w.org)
    h.seed(w.p, "UPDATE email_accounts SET sync_enabled = false WHERE id = "
           "CAST(:a AS uuid)", a=paused)
    _file(w, "paused", aid=paused)
    await _go(w)
    await _go(w, account=paused)
    assert got.calls == ["retry"] and _status(w, retry) == ["done"]


# ── 4 to 6. The budgets ─────────────────────────────────────────────────────


async def test_r8_at_most_30_fetches_start_in_a_minute(box, monkeypatch) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 40)
    picture = _file(w, "logo", name="logo.png", mime="image/png", age=2 * DAY)
    starts: list[float] = []

    def _took(n: int) -> None:
        starts.append(w.clock.now)
        w.clock.now += 0.7 if n % 3 else 5.0

    _on_fetch(got, _took)
    await _go(w, files=35)
    await _go(w)  # a restart, with no time between the two
    assert len(starts) == 40 and got.calls == [f"f{n}" for n in range(40)]
    # A float of the fake clock can miss the last digit.
    assert all(b - a > bf.SPACING_S - 1e-6 for a, b in pairwise(starts))
    assert all(b - a > 60 - 1e-6 for a, b in zip(starts, starts[30:], strict=False))
    assert _status(w, ids[-1], picture) == ["done", "skipped"]


async def test_r8_a_file_with_no_fetch_costs_no_budget(box, monkeypatch) -> None:
    w = box
    ids = [_file(w, "a", name="logo.png", mime="image/png"),
           _file(w, "b", name="all.zip", mime="application/zip")]
    got = h.mailbox(monkeypatch)
    counts, _clean = await _go(w, files=1)
    assert (counts["skipped"], counts["fetches"], got.calls) == (2, 0, [])
    assert w.clock.slept == [] and _status(w, *ids) == ["skipped", "skipped"]


def test_a_second_run_on_the_box_exits_with_2(box, monkeypatch, capsys) -> None:
    ran: list[Any] = []

    async def _never(*a: Any, **kw: Any) -> Any:
        ran.append(a)
        return bf.Counter(), True

    monkeypatch.setattr(bf, "_run", _never)
    argv = ["--org", box.org, "--max-files", "20"]
    other = subprocess.Popen(
        [sys.executable, "-c", "import fcntl, sys, time\n"
         "f = open(sys.argv[1], 'a')\nfcntl.flock(f, fcntl.LOCK_EX)\n"
         "print('held', flush=True)\ntime.sleep(60)", bf.LOCK_PATH],
        stdout=subprocess.PIPE, text=True)
    try:
        assert other.stdout is not None and other.stdout.readline().strip() == "held"
        assert bf.main(argv) == 2 and ran == []
        assert "another run is active" in capsys.readouterr().out
    finally:
        other.kill()
        other.communicate()
    assert bf.main(argv) == 0 and len(ran) == 1, "the kernel freed the lock"


async def test_r8_one_mailbox_at_a_time(box, monkeypatch) -> None:
    w = box
    two = _account(w.p, w.org)
    for n in range(2):
        _file(w, f"one{n}")
        _file(w, f"two{n}", aid=two)
    got = h.mailbox(monkeypatch, one0=b"a", one1=b"a", two0=b"a", two1=b"a")
    real, open_now = got.save_attachment, []

    async def _save(mail: str, pid: str, out: Any, **kw: Any) -> int:
        assert open_now == [], "two fetches at a time"
        open_now.append(pid)
        await asyncio.sleep(0.02)
        open_now.remove(pid)
        return await real(mail, pid, out, **kw)

    monkeypatch.setattr(got, "save_attachment", _save)
    await _go(w, account=None)
    assert [pid[:3] for pid in got.calls] == ["one", "one", "two", "two"]


# ── 7 and 8. The sessions ───────────────────────────────────────────────────


async def test_r8_no_session_is_open_across_a_fetch_or_a_parse(box, monkeypatch) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 3)
    async with _scope(w):
        pool = Pool()
        seen: list[tuple[str, int]] = []
        _on_fetch(got, lambda _n: seen.append(("fetch", pool.out)))
        real = attachment_tools.parse_bounded

        async def _parse(*a: Any, **kw: Any) -> Any:
            seen.append(("parse", pool.out))
            return await real(*a, **kw)

        monkeypatch.setattr(attachment_tools, "parse_bounded", _parse)
        await bf._run([w.org], account=w.aid, max_files=9, after_stop=False)
        assert seen == [("fetch", 0), ("parse", 0)] * 3
        assert (pool.peak, pool.out) == (1, 0) and pool.total > 6
    assert _status(w, *ids) == ["done"] * 3


async def test_r8_a_busy_pool_holds_the_pass_back(box, monkeypatch) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 2)
    async with _scope(w):
        pool = Pool()
        busy: list[tuple[int, int]] = []

        def _pressure() -> str | None:
            if len(got.calls) == 1 and len(busy) < 3:
                busy.append((pool.out, pool.total))
                return "refused"
            return None

        monkeypatch.setattr(shared, "pool_pressure", _pressure)
        await bf._run([w.org], account=w.aid, max_files=9, after_stop=False)
        assert len(busy) == 3 and len(set(busy)) == 1 and busy[0][0] == 0
        assert _status(w, *ids) == ["done", "done"], "it goes on later"

        # A pool that stays busy ends the mailbox, with no session at all.
        monkeypatch.setattr(shared, "pool_pressure", lambda: "pool")
        monkeypatch.setattr(bf, "QUIET_WAIT_S", 0.0)
        before = pool.total
        with pytest.raises(bf._End, match="database_busy"):
            await bf._mailboxes(w.org, w.aid)
        assert pool.total == before


_REFUSED = type("TooManyConnectionsError", (Exception,), {"__module__": "asyncpg"})


def _step_fails(monkeypatch: Any, step: str, fault: Any, times: int) -> tuple[list[int], list[int]]:
    """The first *times* connects of the *step* that ``_ask`` runs meet *fault*.
    The answer is those connects, and the marks of a busy database."""
    connects: list[int] = []
    marks: list[int] = []
    real, real_mark = shared.get_session_factory, db_busy.mark

    def _factory() -> Any:
        frame = sys._getframe(1)
        while frame is not None and frame.f_code is not bf._ask.__code__:
            frame = frame.f_back
        if frame is not None and frame.f_locals["read"].__qualname__.startswith(step):
            connects.append(1)
            if len(connects) <= times:
                raise fault("no")
        return real()

    def _mark() -> None:
        marks.append(1)
        real_mark()

    monkeypatch.setattr(db_busy, "BUSY_WINDOW_S", 0.1)
    monkeypatch.setattr(db_busy, "mark", _mark)
    monkeypatch.setattr(shared, "get_session_factory", _factory)
    return connects, marks


@pytest.mark.parametrize("step", [
    "_mailboxes", "measure_stored_bytes", "older_files", "check_older", "charge_try",
    "probe_files"])
async def test_r8_a_refused_connect_of_a_step_waits_and_goes_on(
    box, monkeypatch, step,
) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 4)
    got.files.update(f1=_http(503), f3=_http(503))
    connects, marks = _step_fails(monkeypatch, step, _REFUSED, 1)
    _counts, clean = await _go(w)
    assert _status(w, *ids) == ["done", "failed", "done", "failed"] and clean
    assert len(marks) == 1 and len(connects) > 1


async def test_r8_a_connect_that_stays_refused_ends_the_mailbox(box, monkeypatch, capsys) -> None:
    w = box
    ids, _got = _files(w, monkeypatch, 1)
    connects, marks = _step_fails(monkeypatch, "older_files", _REFUSED, 99)
    _counts, clean = await _go(w)
    assert "ended=database_busy" in capsys.readouterr().out and not clean
    assert len(connects) == len(marks) == bf.MAX_FAULTS and _status(w, *ids) == [None]


async def test_r8_another_error_of_a_step_ends_the_mailbox_at_once(
    box, monkeypatch, capsys,
) -> None:
    w = box
    _files(w, monkeypatch, 1)
    connects, marks = _step_fails(monkeypatch, "check_older", RuntimeError, 1)
    _counts, clean = await _go(w)
    assert "ended=RuntimeError" in capsys.readouterr().out and not clean
    assert (len(connects), marks) == (1, [])


async def test_r8_a_refused_connect_costs_the_file_no_try(box, monkeypatch) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 2)
    monkeypatch.setattr(db_busy, "BUSY_WINDOW_S", 0.1)
    got.files["f0"] = _REFUSED("too many clients")
    counts, clean = await _go(w)
    assert (counts["errors"], counts["done"], clean) == (1, 1, True)
    assert _status(w, *ids) == [None, "done"]


@pytest.mark.parametrize("fault", [ConnectionRefusedError, TimeoutError])
@pytest.mark.parametrize("place", ["fetch", "save"])
async def test_r8_a_bare_fault_of_our_connect_costs_no_try(
    box, monkeypatch, place, fault,
) -> None:
    """The same classes from the provider wait, and then count a try."""
    w = box
    ids, got = _files(w, monkeypatch, 3)
    monkeypatch.setattr(db_busy, "BUSY_WINDOW_S", 0.1)
    got.files["f1"] = fault()  # from the provider
    real, sessions = shared.get_session_factory, []

    def _factory() -> Any:
        """The connect of one session of ``store_file`` for ``f0`` fails."""
        frame, names = sys._getframe(1), set()
        while frame is not None:
            names.add(frame.f_code.co_name)
            frame = frame.f_back
        if ("fetch_file_for_account" if place == "fetch" else "_save") in names:
            sessions.append(place)
            if len(sessions) == 1:
                raise fault()
        return real()

    monkeypatch.setattr(shared, "get_session_factory", _factory)
    counts, clean = await _go(w)
    assert (counts["errors"], counts["waits"], clean) == (1, 1, True)
    assert _status(w, *ids) == [None, "failed", "done"]
    assert h.text_row(w.p, ids[1]).tries == 1


@pytest.mark.parametrize("fault", [ConnectionRefusedError, TimeoutError, _REFUSED])
async def test_r8_a_fault_of_our_connect_in_a_probe_is_no_outage(
    box, monkeypatch, capsys, fault,
) -> None:
    """The probe says nothing about the mailbox then, so it does not end as
    ``faults``. No file that waited pays for it."""
    w = box
    ids, got = _files(w, monkeypatch, 8)
    await _go(w, files=2)
    got.files.update({f"f{n}": _http(503) for n in range(2, 7)})
    real = shared.get_session_factory

    def _factory() -> Any:
        """The connect of the read of a probe fails."""
        frame = sys._getframe(1)
        while frame is not None:
            if frame.f_code.co_name == "provider_answers":
                raise fault()
            frame = frame.f_back
        return real()

    monkeypatch.setattr(shared, "get_session_factory", _factory)
    counts, clean = await _go(w)
    assert f"ended={fault.__name__} " in capsys.readouterr().out and not clean
    assert counts["waits"] == 5 and got.calls[-1] == "f6"
    assert _status(w, *ids) == ["done"] * 2 + [None] * 6


@pytest.mark.parametrize(("fault", "ours"), [
    (ConnectionRefusedError, True), (TimeoutError, True), (RuntimeError, False)])
async def test_r8_only_a_fault_of_the_network_is_a_fault_of_our_connect(
    box, monkeypatch, fault, ours,
) -> None:
    """A defect in the session seam is no reason to wait for the database."""
    def _factory() -> Any:
        raise fault()

    monkeypatch.setattr(shared, "get_session_factory", _factory)
    with pytest.raises(fault) as caught:
        async with shared.tenant_session(box.org):
            pass
    assert job.no_connection(caught.value) is ours


async def test_r8_an_error_of_the_write_costs_the_file_a_try(box, monkeypatch) -> None:
    """The next file reads, so the fault is of the file."""
    w = box
    ids, _got = _files(w, monkeypatch, 2)
    real = job.store_file

    async def _store(row: Any, *a: Any, **kw: Any) -> Any:
        if str(row.id) == ids[0]:
            raise RuntimeError("no")
        return await real(row, *a, **kw)

    monkeypatch.setattr(job, "store_file", _store)
    counts, _clean = await _go(w)
    row = h.text_row(w.p, ids[0])
    assert counts["errors"] == 1
    assert (row.status, row.error_class, row.tries) == ("failed", "RuntimeError", 1)


async def test_r8_five_faults_of_our_connect_end_the_mailbox(
    box, monkeypatch, capsys,
) -> None:
    w = box
    ids, _got = _files(w, monkeypatch, 10)
    marks: list[int] = []
    monkeypatch.setattr(db_busy, "mark", lambda: marks.append(1))

    async def _store(*_a: Any, **_k: Any) -> Any:
        async with shared.tenant_session(w.org):
            raise AssertionError("the connect fails")

    real_factory = shared.get_session_factory

    def _factory() -> Any:
        frame = sys._getframe(1)
        while frame is not None:
            if frame.f_code is _store.__code__:
                raise ConnectionRefusedError
            frame = frame.f_back
        return real_factory()

    monkeypatch.setattr(job, "store_file", _store)
    monkeypatch.setattr(shared, "get_session_factory", _factory)
    counts, clean = await _go(w)
    assert counts["errors"] == len(marks) == bf.MAX_FAULTS + bf.PROBES and not clean
    assert "ended=faults" in capsys.readouterr().out
    assert _status(w, *ids) == [None] * 10


# ── The probes ──────────────────────────────────────────────────────────────


async def _probes(w: Any, *, limit: int = 3, leave: Any = (), leave_mails: Any = ()) -> Any:
    async with _scope(w), shared.tenant_session(w.org) as db:
        done, due = await job.probe_files(
            db, w.aid, limit=limit, leave=leave, leave_mails=leave_mails)
    return [str(r.id) for r in done], [str(r.id) for r in due]


async def test_r8_a_probe_reads_only_a_file_that_can_prove_the_mailbox(box, monkeypatch) -> None:
    w = box
    done = _file(w, "done")
    trash = _file(w, "trash", folder="trash")
    other = _file(w, "other", aid=_account(w.p, w.org))
    for att in (done, trash, other):
        _put(w, att, text="words")
    _put(w, _file(w, "skipped"), status="skipped", reason="gone")
    _file(w, "logo", name="logo.png", mime="image/png")
    left, left_mail = _file(w, "left"), _file(w, "left_mail")
    mid = h.mail(w.p, w.org, w.aid, age=2 * DAY)
    pair = {h.attach(w.p, w.org, mid, "a.txt", mime="text/plain") for _ in range(2)}
    mail = str(h.rows(w.p, "SELECT message_id FROM email_attachments WHERE id = "
                      "CAST(:a AS uuid)", a=left_mail)[0][0])
    got, due = await _probes(w, leave={left}, leave_mails={mail})
    assert got == [done]
    assert len(due) == 1 and set(due) < pair, "one file of each mail"


async def test_r8_the_probes_come_from_any_place(box, monkeypatch) -> None:
    """A fixed order would meet the same bad files in each run."""
    w = box
    for n in range(60):
        att = _file(w, f"f{n}")
        if n % 2:
            _put(w, att, text="words")
    seen = [await _probes(w) for _ in range(4)]
    for kind in (0, 1):
        assert all(len(one[kind]) == 3 for one in seen)
        assert len({frozenset(one[kind]) for one in seen}) > 1


async def test_r8_a_file_with_no_bytes_proves_nothing(box, monkeypatch) -> None:
    w = box
    att = _file(w, "a")
    got = h.mailbox(monkeypatch, a=b"")
    async with h.as_app(w.p, w.org):
        for content, answer in ((b"", False), (_http(404), False), (b"words", True)):
            got.files["a"] = content
            row = SimpleNamespace(id=att, account_id=w.aid)
            assert await job.provider_answers(row) is answer
        gone = SimpleNamespace(id=uuid.uuid4(), account_id=w.aid)
        assert await job.provider_answers(gone) is False


async def test_r8_a_probe_does_not_wait_for_a_slow_provider(box, monkeypatch) -> None:
    w = box
    att = _file(w, "a")
    got = h.mailbox(monkeypatch, a=b"words")
    real = got.save_attachment

    async def _slow(*a: Any, **kw: Any) -> int:
        await asyncio.sleep(3)
        return await real(*a, **kw)

    monkeypatch.setattr(got, "save_attachment", _slow)
    monkeypatch.setattr(job, "RUN_BUDGET_S", 0.5)
    async with h.as_app(w.p, w.org):
        assert not await job.provider_answers(SimpleNamespace(id=att, account_id=w.aid))


async def test_r8_a_probe_is_the_one_try_of_its_file(box, monkeypatch) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 10)
    got.files.update({f"f{n}": _http(503) for n in range(5)})
    _parse_gives(monkeypatch, "This file has a password.")
    await _go(w)
    assert [h.text_row(w.p, att).tries for att in ids] == [1] * 10
    assert len(got.calls) == 10


async def test_r8_a_stop_before_a_probe_ends_the_pass(box, monkeypatch, capsys) -> None:
    w = box
    _history(w)
    _ids, got = _files(w, monkeypatch, 9)
    await _go(w, files=2)
    real = got.save_attachment

    async def _save(*a: Any, **kw: Any) -> int:
        if len(got.calls) == 6:  # the fifth fault
            await asyncio.to_thread(_stop, w)
        return await real(*a, **kw)

    monkeypatch.setattr(got, "save_attachment", _save)
    got.files = dict.fromkeys(got.files, _http(503))
    await _go(w)
    assert len(got.calls) == 7 and "ended=stopped" in capsys.readouterr().out


async def test_r8_a_fault_of_one_mailbox_stays_in_the_exit_code(box, monkeypatch) -> None:
    w = box
    bad, fine = _file(w, "bad"), _file(w, "fine", aid=_account(w.p, w.org))
    h.mailbox(monkeypatch, bad=_http(503), fine=b"words")
    _counts, clean = await _go(w, account=None)
    assert _status(w, bad, fine) == [None, "done"] and not clean


# ── 9 and 10. The Stop of the mail history ──────────────────────────────────


def _history(w: Any, *, dates: bool = True) -> None:
    """A mailbox with an open history run."""
    w.aid = _account(w.p, w.org, history=True)
    _reopen(w, dates=dates)


def _reopen(w: Any, *, dates: bool = True) -> None:
    h.seed(w.p, "UPDATE email_accounts SET import_phase = 'history', "
           "import_since = now() - interval '60 days', import_reached_at = "
           "CASE WHEN :d THEN now() - interval '30 days' END "
           "WHERE id = CAST(:a AS uuid)", a=w.aid, d=dates)


def _stop(w: Any) -> None:
    """The real statement of the Stop route."""
    h.seed(w.p, import_history._STOP_SQL + "true", id=w.aid)


async def test_r8_a_stop_of_the_history_ends_the_pass(box, monkeypatch) -> None:
    w = box
    _history(w)
    ids, got = _files(w, monkeypatch, 5)
    _on_fetch(got, lambda n: _stop(w) if n == 2 else None)
    counts, clean = await _go(w)
    assert got.calls == ["f0", "f1"] and clean, "only the file in flight lands"
    assert _status(w, *ids) == ["done", "done", None, None, None]
    assert counts["done"] == 2
    # A new run never goes past the Stop by itself.
    assert (await _go(w))[0]["fetches"] == 0


@pytest.mark.parametrize("dates", [True, False])
async def test_r8_a_mailbox_that_was_cut_needs_after_stop(box, monkeypatch, capsys, dates) -> None:
    w = box
    _history(w, dates=dates)
    _stop(w)
    ids, got = _files(w, monkeypatch, 2)
    await _go(w)
    assert got.calls == [] and f"{w.aid}: ended=cut" in capsys.readouterr().out
    async with _scope(w):
        assert (await bf._estimate([w.org], w.aid, False))["files"] == 0
        assert (await bf._estimate([w.org], w.aid, True))["files"] == 2
    assert "state=cut files=2" in capsys.readouterr().out
    await _go(w, after_stop=True)
    assert _status(w, *ids) == ["done", "done"]


async def test_r8_a_new_stop_ends_a_run_that_reads_past_an_old_one(box, monkeypatch) -> None:
    w = box
    _history(w)
    _stop(w)
    _ids, got = _files(w, monkeypatch, 5)
    _on_fetch(got, lambda n: {1: _reopen, 2: _stop}.get(n, lambda _w: None)(w))
    await _go(w, after_stop=True)
    assert got.calls == ["f0", "f1"]


def _end_at_its_date(w: Any) -> None:
    """The real end of an extend that read down to its date (EM-T6g)."""
    [[since]] = h.rows(w.p, "SELECT import_since FROM email_accounts "
                       "WHERE id = CAST(:a AS uuid)", a=w.aid)
    h.seed(w.p, scheduler._HISTORY_DONE.text, id=w.aid, floor=since)


async def test_r8_a_history_that_ended_at_its_date_is_read(box, monkeypatch) -> None:
    w = box
    _history(w)
    _end_at_its_date(w)
    ids, _got = _files(w, monkeypatch, 2)
    await _go(w)
    assert _status(w, *ids) == ["done", "done"]
    # The storage limit writes the same columns as Stop.
    _reopen(w)
    h.seed(w.p, scheduler._HISTORY_CUT.text, id=w.aid)
    cut = h.rows(w.p, f"SELECT {history_cut_sql('ea')} FROM email_accounts ea "
                 "WHERE ea.id = CAST(:a AS uuid)", a=w.aid)[0][0]
    assert cut is True


async def test_r8_a_rate_with_no_time_reads_unknown(box, monkeypatch, capsys) -> None:
    w = box
    _files(w, monkeypatch, 1)
    real = job.store_file

    async def _store(*a: Any, **kw: Any) -> Any:
        return replace(await real(*a, **kw), fetch_s=0.0)

    monkeypatch.setattr(job, "store_file", _store)
    await _go(w)
    assert "files_a_minute=unknown" in capsys.readouterr().out


async def test_r8_a_mailbox_that_was_paused_before_the_run_is_no_fault(
    box, monkeypatch, capsys,
) -> None:
    w = box
    h.seed(w.p, "UPDATE email_accounts SET sync_enabled = false WHERE id = CAST(:a AS uuid)",
           a=w.aid)
    _ids, got = _files(w, monkeypatch, 1)
    async with _scope(w):
        await bf._estimate([w.org], w.aid, False)
    assert "state=paused" in capsys.readouterr().out
    _counts, clean = await _go(w)
    assert clean and got.calls == [] and "ended=paused" in capsys.readouterr().out


@pytest.mark.parametrize(("since", "reached"), [(None, None), (None, 30), (60, None), (30, 30)])
async def test_r8_a_first_import_is_no_cut_history(box, monkeypatch, since, reached) -> None:
    """Each first import ends in the phase ``done``, with no ``history_before``."""
    w = box
    _dates(w, before=None, phase="done", since=since, reached=reached)
    ids, _got = _files(w, monkeypatch, 2)
    async with _scope(w):
        assert (await bf._estimate([w.org], w.aid, False))["files"] == 2
    await _go(w)
    assert _status(w, *ids) == ["done", "done"]


def _dates(w: Any, *, before: int | None, phase: str | None, since: int | None,
           reached: int | None) -> None:
    now = datetime.now(UTC)
    h.seed(w.p, "UPDATE email_accounts SET history_before = :b, import_phase = :p, "
           "import_since = :s, import_reached_at = :r WHERE id = CAST(:a AS uuid)",
           a=w.aid, p=phase, **{name: None if days is None else now - days * DAY
                                for name, days in (("b", before), ("s", since), ("r", reached))})


@pytest.mark.parametrize(("before", "phase", "since", "reached", "cut"), [
    (1, "done", 30, 30, True), (1, "done", 10, 30, True), (1, "done", 60, 30, False),
    (1, "done", None, 30, True), (1, "done", 60, None, True), (1, "done", None, None, True),
    (1, "history", 30, 30, False), (1, None, 30, 30, False),
    (None, "done", 30, 30, False), (None, "done", None, None, False)])
async def test_r8_the_dates_of_a_cut_history(box, before, phase, since, reached, cut) -> None:
    """The answer is never NULL."""
    w = box
    _dates(w, before=before, phase=phase, since=since, reached=reached)
    assert h.rows(w.p, f"SELECT {history_cut_sql('ea')} FROM email_accounts ea "
                  "WHERE ea.id = CAST(:a AS uuid)", a=w.aid)[0][0] is cut


def test_the_cut_takes_a_plain_alias_only() -> None:
    with pytest.raises(ValueError, match="alias"):
        history_cut_sql("ea; DROP")


async def test_r8_a_removal_after_a_stop_keeps_the_mailbox_cut(box, monkeypatch, capsys) -> None:
    w = box
    _history(w)
    _stop(w)

    def _remove(days: int) -> None:
        h.seed(w.p, storage._ADVANCE_IMPORT_SINCE.text, aid=w.aid,
               before=datetime.now(UTC) - days * DAY)

    _remove(10)  # past ``import_reached_at``
    ids, got = _files(w, monkeypatch, 1)
    await _go(w)
    assert got.calls == [] and "ended=cut" in capsys.readouterr().out
    # A run that ended at its date is no Stop, and a removal below it is none.
    _reopen(w)
    _end_at_its_date(w)
    _remove(40)
    await _go(w)
    assert _status(w, *ids) == ["done"]


@pytest.mark.parametrize("files", [2, 4])
async def test_r8_a_pause_in_the_middle_is_not_done(box, monkeypatch, capsys, files) -> None:
    w = box
    _ids, got = _files(w, monkeypatch, files)
    _on_fetch(got, lambda n: h.seed(
        w.p, "UPDATE email_accounts SET sync_enabled = false WHERE id = CAST(:a AS uuid)",
        a=w.aid) if n == 2 else None)
    counts, clean = await _go(w)
    assert got.calls == ["f0", "f1"] and not clean and counts["left"] == 0
    assert "ended=paused" in capsys.readouterr().out


# ── 11 and 12. The check before a fetch, and the faults ─────────────────────


async def test_r8_a_file_that_the_job_read_meanwhile_is_not_fetched(box, monkeypatch) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 4)

    def _meanwhile(n: int) -> None:
        if n == 1:
            _put(w, ids[1], text="the job was first")
            h.seed(w.p, "UPDATE email_messages SET folder = 'trash' WHERE id = "
                   "(SELECT message_id FROM email_attachments WHERE id = CAST(:a AS uuid))",
                   a=ids[2])

    _on_fetch(got, _meanwhile)
    counts, _clean = await _go(w)
    assert got.calls == ["f0", "f3"] and counts["left"] == 2
    assert h.text_row(w.p, ids[1]).text == "the job was first"


async def test_r8_a_file_that_goes_during_its_fetch_is_not_counted(box, monkeypatch) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 1)
    _on_fetch(got, lambda _n: h.seed(
        w.p, "DELETE FROM email_attachments WHERE id = CAST(:a AS uuid)", a=ids[0]))
    counts, _clean = await _go(w)
    assert (counts["done"], counts["lost"]) == (0, 1)


async def test_r8_a_failed_file_gets_one_try_in_a_run(box, monkeypatch) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 2)
    got.files["f1"] = _http(404)
    _parse_gives(monkeypatch, "This file has a password.")
    for tries in range(1, job.MAX_TRIES + 1):
        await _go(w)
        assert h.text_row(w.p, ids[0]).tries == tries
        assert got.calls == ["f0", "f1"] * tries
    assert (await _go(w))[0]["fetches"] == 0
    assert _status(w, *ids) == ["failed", "skipped"]


@pytest.mark.parametrize("signed_in", [True, False])
async def test_r8_a_refusal_of_the_mailbox_ends_it_with_no_row(
    box, monkeypatch, capsys, signed_in,
) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 6)
    got.files = dict.fromkeys(got.files, _http(429))
    got.signed_in = signed_in
    counts, clean = await _go(w)
    assert counts["fetches"] == counts["waits"] == len(bf.BACKOFF_S) + 1 and not clean
    assert [s for s in w.clock.slept if s in bf.BACKOFF_S] == list(bf.BACKOFF_S)
    assert _status(w, *ids) == [None] * 6
    assert "ended=provider_refused" in capsys.readouterr().out


async def test_r8_a_file_that_reads_starts_the_back_off_again(box, monkeypatch) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 12)
    got.files.update({f"f{n}": _http(429) for n in range(0, 12, 2)})
    _counts, clean = await _go(w)
    assert clean and _status(w, *ids) == [None, "done"] * 6
    assert [s for s in w.clock.slept if s in bf.BACKOFF_S] == [bf.BACKOFF_S[0]] * 6


async def test_r8_a_mailbox_that_fills_up_ends_the_pass(box, monkeypatch, capsys) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 3)
    _on_fetch(got, lambda n: h.seed(
        w.p, "UPDATE email_accounts SET stored_bytes = :b WHERE id = CAST(:a AS uuid)",
        b=storage.storage_limit_bytes(), a=w.aid) if n == 2 else None)
    await _go(w)
    assert got.calls == ["f0", "f1"] and _status(w, *ids) == ["done", None, None]
    assert "ended=at_limit" in capsys.readouterr().out


async def test_r8_a_file_that_went_before_its_turn_is_not_fetched(box, monkeypatch) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 3)
    _on_fetch(got, lambda n: h.seed(
        w.p, "DELETE FROM email_attachments WHERE id = CAST(:a AS uuid)", a=ids[1])
        if n == 1 else None)
    counts, _clean = await _go(w)
    assert got.calls == ["f0", "f2"] and (counts["fetches"], counts["left"]) == (2, 1)


async def test_r8_a_stop_before_the_first_file_ends_the_pass(box, monkeypatch, capsys) -> None:
    """The mailbox was open when the run listed it."""
    w = box
    _history(w)
    _ids, got = _files(w, monkeypatch, 2)
    real = job.older_files

    async def _older(*a: Any, **kw: Any) -> Any:
        rows = await real(*a, **kw)
        await asyncio.to_thread(_stop, w)
        return rows

    monkeypatch.setattr(job, "older_files", _older)
    await _go(w)
    assert got.calls == [] and "ended=stopped" in capsys.readouterr().out


def _bad_and_good(w: Any, monkeypatch: Any, fault: Any, good: int) -> tuple[Any, Any, Any]:
    """5 files at the head that always meet *fault*, and *good* older ones."""
    ids, got = _files(w, monkeypatch, 5 + good)
    got.files.update({f"f{n}": fault for n in range(5)})
    return ids[:5], ids[5:], got


@pytest.mark.parametrize(("fault", "good"), [
    (httpx.ReadTimeout("slow"), 300), (_http(503), 7), (_http(403), 7),
    (_wrapped(403), 7)])
async def test_r8_files_that_never_read_do_not_block_the_older_ones(
    box, monkeypatch, fault, good,
) -> None:
    w = box
    bad, fine, got = _bad_and_good(w, monkeypatch, fault, good)
    for tries in range(1, job.MAX_TRIES + 1):
        counts, clean = await _go(w)
        assert clean and counts["waits"] == 5
        assert _status(w, *fine) == ["done"] * good, "the first run reads each one"
        # From the second run on, only a file of before can prove the mailbox.
        rows = [h.text_row(w.p, att) for att in bad]
        assert [(r.status, r.tries) for r in rows] == [("failed", tries)] * 5
    assert (await _go(w))[0]["fetches"] == 0, "they are final"
    good_calls = [pid for pid in got.calls if pid not in {f"f{n}" for n in range(5)}]
    assert len(good_calls) == good + 2, "two later runs read one good file again"


async def test_r8_one_file_that_never_reads_is_final_after_three_runs(box, monkeypatch) -> None:
    """Fewer than 5 faults, and no due file after it: the pass asks at its end."""
    w = box
    ids, got = _files(w, monkeypatch, 3)
    got.files["f2"] = _http(503)  # the oldest one
    for tries in range(1, job.MAX_TRIES + 1):
        assert (await _go(w))[1] and h.text_row(w.p, ids[2]).tries == tries
    assert (await _go(w))[0]["fetches"] == 0 and _status(w, *ids[:2]) == ["done"] * 2


@pytest.mark.parametrize("fault", [_http(503), _http(403), httpx.ReadTimeout("slow")])
async def test_r8_an_outage_costs_no_try_and_loses_nothing(
    box, monkeypatch, capsys, fault,
) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 15)
    assert (await _go(w, files=1))[0]["done"] == 1
    text_of = got.files
    got.files = dict.fromkeys(text_of, fault)
    for _ in range(3):
        before = len(got.calls)
        counts, clean = await _go(w)
        assert not clean and _status(w, *ids) == ["done"] + [None] * 14
        assert len(got.calls) - before == counts["fetches"] <= bf.MAX_FAULTS + 2 * bf.PROBES
    assert capsys.readouterr().out.count("ended=faults") == 3
    got.files = text_of
    assert (await _go(w))[1] and _status(w, *ids) == ["done"] * 15


@pytest.mark.parametrize(("cap", "fetches", "ended"), [
    (1000, 11, "faults"), (7, 7, "max_files"), (9, 9, "max_files")])
async def test_r8_the_probes_keep_the_budget(
    box, monkeypatch, capsys, cap, fetches, ended,
) -> None:
    """5 faults, then 3 files that it read before, then 3 due ones. A cap of 7
    ends in the first kind of probe, and a cap of 9 in the second."""
    w = box
    _ids, got = _files(w, monkeypatch, 15)
    starts: list[float] = []
    real = got.save_attachment

    async def _save(*a: Any, **kw: Any) -> int:
        starts.append(w.clock.now)
        return await real(*a, **kw)

    monkeypatch.setattr(got, "save_attachment", _save)
    await _go(w, files=4)
    got.files = dict.fromkeys(got.files, _http(503))
    counts, _clean = await _go(w, files=cap)
    assert counts["fetches"] == fetches and len(starts) == 4 + fetches
    probes = got.calls[4 + bf.MAX_FAULTS:]
    before = {f"f{n}" for n in range(4)}
    assert [pid in before for pid in probes] == [True, True, True, False, False, False][
        :fetches - bf.MAX_FAULTS]
    assert all(b - a > bf.SPACING_S - 1e-6 for a, b in pairwise(starts)), starts
    assert f"ended={ended}" in capsys.readouterr().out


async def test_r8_a_bad_file_does_not_hide_another_file_of_its_mail(box, monkeypatch) -> None:
    w = box
    mid = h.mail(w.p, w.org, w.aid, age=2 * DAY)
    bad, fine = (h.attach(w.p, w.org, mid, "a.txt", mime="text/plain", pid=pid)
                 for pid in ("bad", "fine"))
    _file(w, "older", age=3 * DAY)
    got = h.mailbox(monkeypatch, bad=_http(503), fine=b"words", older=b"words")
    await _go(w)
    assert got.calls == ["bad", "older"] and _status(w, bad, fine) == ["failed", None]
    await _go(w)
    assert _status(w, bad, fine) == ["failed", "done"]


# ── 13. The storage limit ───────────────────────────────────────────────────


async def test_r8_the_storage_limit_ends_the_mailbox(box, monkeypatch, capsys) -> None:
    w = box
    ids, got = _files(w, monkeypatch, 4)
    got.files = {pid: "".join(uuid.uuid4().hex for _ in range(2000)).encode()
                 for pid in got.files}
    monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 1)
    await _go(w)
    assert got.calls == [], "the meter of the start"
    async with _scope(w), shared.tenant_session(w.org) as db:
        now = await storage.measure_stored_bytes(db, w.aid)
    # The pass itself fills the mailbox. No sync cycle measures it meanwhile.
    monkeypatch.setattr(storage, "storage_limit_bytes", lambda: now + 40_000)
    monkeypatch.setattr(bf, "METER_EVERY", 2)
    counts, clean = await _go(w)
    assert (counts["done"], counts["fetches"], clean) == (2, 2, True)
    assert _status(w, *ids) == ["done", "done", None, None]
    assert capsys.readouterr().out.count("ended=at_limit") == 2


async def test_r8_the_meter_runs_after_a_stored_text_only(box, monkeypatch) -> None:
    w = box
    _files(w, monkeypatch, 2)
    for n in range(3):
        _file(w, f"p{n}", name="logo.png", mime="image/png", age=4 * DAY)
    monkeypatch.setattr(bf, "METER_EVERY", 2)
    real, calls = storage.measure_stored_bytes, []

    async def _measure(*a: Any) -> Any:
        calls.append(1)
        return await real(*a)

    monkeypatch.setattr(storage, "measure_stored_bytes", _measure)
    await _go(w)
    assert len(calls) == 2, "the start, and the second text"


# ── 14. The estimate ────────────────────────────────────────────────────────


async def test_r8_the_estimate_counts_and_fetches_nothing(box, monkeypatch, capsys) -> None:
    w = box
    h.switches(monkeypatch, orgs="")
    ids = [_file(w, "a", size=1000), _file(w, "b", size=None), _file(w, "c", size=2500),
           _file(w, "d", name="logo.png", mime="image/png"),
           _file(w, "e", size=job.MAX_BYTES + 1)]
    _file(w, "f", age=timedelta(hours=1))
    got = h.mailbox(monkeypatch)
    async with _scope(w):
        total = await bf._estimate([w.org], w.aid, False)
    assert dict(total) == {"files": 5, "fetch": 3, "bytes": 3500, "unknown": 1}
    assert bf._shown(bf.Counter(fetch=25_200))["shortest_hours"] == 14.0
    assert got.calls == [] and _status(w, *ids) == [None] * 5
    out = capsys.readouterr().out
    assert "state=ready files=5 fetch=3 bytes=3500 unknown=1 shortest_hours=0.0" in out


# ── 15 and 16. Dark, and the tenants ────────────────────────────────────────


@pytest.mark.parametrize(("orgs", "ocr", "extra", "code"), [
    ("one", True, ["--max-files", "20"], 2),
    ("both", True, [], 2),
    ("both", True, ["--max-files", "19"], 2),
    ("both", False, ["--max-files", "20"], 2),
    ("both", False, ["--max-files", "20", "--without-ocr"], 0),
    ("both", True, ["--max-files", "20"], 0),
])
def test_the_gate_of_a_run(box, monkeypatch, capsys, orgs, ocr, extra, code) -> None:
    w = box
    h.switches(monkeypatch, orgs=w.org if orgs == "one" else f"{w.org},{w.p.org_b}")
    monkeypatch.setattr(attachment_ocr, "ocr_enabled", lambda: ocr)
    ran: list[Any] = []

    async def _seen(orgs: list[str], **_kw: Any) -> Any:
        ran.append(orgs)
        return bf.Counter(), True

    monkeypatch.setattr(bf, "_run", _seen)
    assert bf.main(["--org", w.org, "--org", w.p.org_b, *extra]) == code
    assert ran == ([[w.org, w.p.org_b]] if code == 0 else [])
    out = capsys.readouterr().out
    assert f"ATTACHMENT_OCR is {'on' if ocr else 'off'}." in out
    assert ("needs --max-files N, 20 or more" in out) == (extra[1:] in ([], ["19"]))


def test_an_org_that_is_named_twice_runs_once(box, monkeypatch) -> None:
    """A second pass in one run fetches a failed file again and counts a second try.
    Mutation: ``list(args.org)`` with no dedupe."""
    w = box
    h.switches(monkeypatch, orgs=w.org)
    ran: list[Any] = []

    async def _seen(orgs: list[str], *_a: Any, **_kw: Any) -> Any:
        ran.append(orgs)
        return bf.Counter(), True

    async def _counted(orgs: list[str], *_a: Any, **_kw: Any) -> Any:
        ran.append(orgs)
        return bf.Counter()

    monkeypatch.setattr(bf, "_run", _seen)
    monkeypatch.setattr(bf, "_estimate", _counted)
    twice = ["--org", w.org, "--org", w.org.upper()]
    assert bf.main([*twice, "--max-files", "20", "--without-ocr"]) == 0
    assert bf.main([*twice, "--estimate"]) == 0
    assert ran == [[w.org], [w.org]]


def test_an_account_that_matches_no_mailbox_exits_with_2(box, monkeypatch, capsys) -> None:
    async def _none(*_a: Any, **_k: Any) -> list[Any]:
        return []

    monkeypatch.setattr(bf, "_mailboxes", _none)
    argv = ["--org", box.org, "--account", str(uuid.uuid4())]
    for extra in (["--estimate"], ["--max-files", "20"]):
        assert bf.main([*argv, *extra]) == 2
        assert "no mailbox of the orgs matches" in capsys.readouterr().out
    # An org with no mailbox is no mistake of the operator.
    assert bf.main(["--org", box.org, "--estimate"]) == 0


def test_the_last_line_says_that_files_met_a_fault(box, monkeypatch, capsys) -> None:
    for counts, last in ((bf.Counter(done=1, waits=2, errors=1), "Not complete: 3 files met a fault. Wait some hours"),
                         (bf.Counter(done=1), "total: done=1")):
        async def _ends(*_a: Any, _counts: Any = counts, **_k: Any) -> Any:
            return _counts, True

        monkeypatch.setattr(bf, "_run", _ends)
        assert bf.main(["--org", box.org, "--max-files", "20"]) == 0
        assert capsys.readouterr().out.splitlines()[-1].startswith(last)


def test_a_run_that_ends_with_a_fault_exits_with_1(box, monkeypatch) -> None:
    for clean, code in ((True, 0), (False, 1)):
        async def _ends(*_a: Any, _clean: bool = clean, **_k: Any) -> Any:
            return bf.Counter(), _clean

        monkeypatch.setattr(bf, "_run", _ends)
        assert bf.main(["--org", box.org, "--max-files", "20"]) == code


async def test_r8_a_second_tenant_gets_no_row(box, monkeypatch) -> None:
    w = box
    theirs = _account(w.p, w.p.org_b)
    other = _file(w, "b0", aid=theirs, org=w.p.org_b)
    ids, got = _files(w, monkeypatch, 1)
    await _go(w, account=None)
    assert _status(w, *ids, other) == ["done", None]
    # The mailbox of one tenant with the id of the other one reads nothing.
    with pytest.raises(bf._NoMailbox):
        await _go(w, account=theirs)
    with pytest.raises(bf._NoMailbox):
        await _go(w, org=w.p.org_b)
    assert got.calls == ["f0"] and _status(w, other) == [None]


# ── 17. The privacy ─────────────────────────────────────────────────────────


async def test_r8_the_output_holds_no_text_of_the_mail(box, monkeypatch, capsys) -> None:
    w = box
    ids = [_file(w, "a", name="secret-order.txt"), _file(w, "b", name="secret-order.txt")]
    h.mailbox(monkeypatch, a=b"secret total 77", b=b"secret total 78")
    with monkeypatch.context() as m:
        m.setattr(job, "VERSION", 99_999)  # over SMALLINT: the write fails
        counts, _clean = await _go(w)
    assert counts["errors"] == 2 and _status(w, *ids) == [None, None]
    await _go(w)

    async def _fails(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("secret total 79")

    with monkeypatch.context() as m:
        m.setattr(job, "older_files", _fails)
        assert (await _go(w))[1] is False
    got = capsys.readouterr()
    said = got.out + got.err
    assert "error=DBAPIError" in said and "ended=RuntimeError" in said
    for word in ("secret", "Our order", "acme", "Acme", h.SUFFIX):
        assert word not in said, word


def test_an_error_of_the_run_prints_its_class_only(box, monkeypatch, capsys) -> None:
    async def _fails(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("secret total 80")

    monkeypatch.setattr(bf, "_run", _fails)
    assert bf.main(["--org", box.org, "--max-files", "20"]) == 1
    got = capsys.readouterr()
    assert "Failed: RuntimeError" in got.out and "secret" not in got.out + got.err


# ── 18. An IMAP mailbox, and the rate ───────────────────────────────────────


class _Redis:
    """The cache of the IMAP files, with the time that each entry stays."""

    def __init__(self) -> None:
        self.kept: dict[str, bytes] = {}
        self.times: list[int] = []

    async def get(self, name: str) -> bytes | None:
        return self.kept.get(name)

    async def setex(self, name: str, seconds: int, value: bytes) -> None:
        self.kept[name] = value
        self.times.append(seconds)


def _imap(monkeypatch: Any) -> tuple[_Redis, list[int], set[int]]:
    """A fake mail server: the size of each read, and the sizes that fail. A size
    names the mail, because each mail of a test has another count of files."""
    reads: list[int] = []
    down: set[int] = set()

    async def _mail(_pid: str, wants: list[Any], **_kw: Any) -> Any:
        reads.append(len(wants))
        if len(wants) in down:
            raise OSError("the server closed the connection")
        return [b"words"] * len(wants), None, None

    async def _yes() -> bool:
        return True

    async def _loader(_db: Any, _account: str) -> Any:
        return SimpleNamespace(authenticate=_yes, get_checked_mail=_mail,
                               close_open_connection=_yes), None, "x"

    redis = _Redis()
    monkeypatch.setattr(imap_files, "_provider_for_account_any", _loader)
    monkeypatch.setattr(imap_files, "get_tenant_redis", lambda **_kw: redis)
    return redis, reads, down


def _imap_mail(w: Any, aid: str, files: int, *, age: timedelta = 2 * DAY) -> list[str]:
    mid = h.mail(w.p, w.org, aid, age=age)
    return [h.attach(w.p, w.org, mid, f"{n}.txt", mime="text/plain") for n in range(files)]


async def test_r8_three_files_of_an_imap_mail_cost_one_read(box, monkeypatch) -> None:
    w = box
    aid = _account(w.p, w.org, provider="imap")
    ids = _imap_mail(w, aid, 3)
    redis, reads, _down = _imap(monkeypatch)
    await _go(w, account=aid)
    assert reads == [3] and _status(w, *ids) == ["done"] * 3
    assert redis.times == [imap_files.BACKGROUND_KEEP_S] * 3


async def test_r8_an_imap_mail_with_six_bad_files_is_one_fault(box, monkeypatch) -> None:
    w = box
    aid = _account(w.p, w.org, provider="imap")
    bad = _imap_mail(w, aid, 6)
    picture = h.attach(w.p, w.org, str(h.rows(
        w.p, "SELECT message_id FROM email_attachments WHERE id = CAST(:a AS uuid)",
        a=bad[0])[0][0]), "logo.png", mime="image/png")
    fine = [*_imap_mail(w, aid, 1, age=3 * DAY), *_imap_mail(w, aid, 2, age=4 * DAY)]
    _redis, reads, down = _imap(monkeypatch)
    down.add(7)  # with the picture
    for tries in range(1, job.MAX_TRIES + 1):
        assert (await _go(w, account=aid))[1]
        assert _status(w, *fine) == ["done"] * 3
        assert [h.text_row(w.p, att).tries for att in bad] == [tries] * 6
        assert reads.count(7) == tries, "one read of the mail in a run"
        # The picture needs no fetch, so it never waits and never fails.
        assert _status(w, picture) == [None if tries == 1 else "skipped"]
    assert (await _go(w, account=aid))[0]["fetches"] == 0


@pytest.mark.parametrize("whole", [True, False])
async def test_a_refusal_of_one_file_is_no_refusal_of_its_mail(monkeypatch, whole) -> None:
    no = ProviderFileRefused("busy", "Not now.", 503)

    async def _read(_pending: Any) -> Any:
        return imap_files.MailRead(files={"a": no}, refused=no if whole else None)

    monkeypatch.setattr(imap_files, "read_mail", _read)
    with pytest.raises(HTTPException) as caught:
        await imap_files.read_pending(SimpleNamespace(
            pending=object(), row=SimpleNamespace(id="a")))
    assert isinstance(caught.value, imap_files.MailReadFailed) is whole
    assert caught.value.status_code == 503


async def test_r8_a_file_from_the_cache_proves_nothing(box, monkeypatch) -> None:
    w = box
    aid = _account(w.p, w.org, provider="imap")
    fine = _imap_mail(w, aid, 2)
    redis, _reads, down = _imap(monkeypatch)
    await _go(w, account=aid)
    assert _status(w, *fine) == ["done"] * 2 and len(redis.kept) == 2
    down.update({1, 2, 3})  # the server is down, and Redis holds the two files
    # A mail that waits, and an older one whose files a member opened before.
    waits, opened = _imap_mail(w, aid, 3), _imap_mail(w, aid, 1, age=5 * DAY)
    with organization_scope(w.org):
        redis.kept[imap_files.key("email-att-imap", opened[0])] = b"words"
    _counts, clean = await _go(w, account=aid)
    assert not clean and _status(w, *waits, *opened) == [None] * 3 + ["done"]


async def test_r8_the_rate_follows_the_time_of_the_fetches(box, monkeypatch, capsys) -> None:
    w = box
    _ids, got = _files(w, monkeypatch, 3)
    got.files["f2"] = _http(404)  # no bytes, so it is not in the rate
    real = got.save_attachment

    async def _save(*a: Any, **kw: Any) -> int:
        await asyncio.sleep(0.2)
        return await real(*a, **kw)

    monkeypatch.setattr(got, "save_attachment", _save)
    await _go(w)
    said = re.search(r"rate: provider=microsoft files=2 bytes=14 fetch_seconds=([\d.]+) "
                     r"files_a_minute=([\d.]+)", capsys.readouterr().out)
    assert said is not None
    assert 0.4 <= float(said[1]) < 5
    assert abs(float(said[2]) - 120 / float(said[1])) < 0.15 * float(said[2])
