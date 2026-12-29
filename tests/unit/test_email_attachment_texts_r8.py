"""R8 — WS-MIQ MIQ-2 (task 5656): the text of each file of new mail, once.

Spec: ``project-docs/specs/mail_intelligence.md`` §5.1 and §9.2. The hook, the
job, the queue, the table and the text route run against a REAL Postgres, as a
role with no BYPASSRLS. The mail provider is a fake. The text parse of a PDF is
the real one, in its confined child, unless a test says otherwise.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``::

    eval "$(METORITE_SCRATCH_SLOT=18 bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_attachment_texts_r8.py -p no:xdist -v -rs
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from acb_common.db import bind_tenant, release_tenant
from acb_skills import attachment_ocr, attachment_tools
from acb_skills.attachment_text import Extracted, ReaderBusy, ReaderGaveUp, ReaderStopped
from email_ingestion import storage
from email_ingestion.persist import ATTACHMENT_UPSERT_BY_ID, attachment_params
from email_ingestion.providers.base import ProviderFileRefused
from fastapi import HTTPException
from gateway.routes.email.transport import attachment_texts as job
from gateway.routes.email.transport import attachments as att_mod
from sqlalchemy import text

from tests.unit import _miq_mail_files as h
from tests.unit._attachment_provider import put_provider
from tests.unit.test_email_keep_separate import _assert_non_priv
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


@pytest.fixture
def box(promoted, app_engine, monkeypatch):  # noqa: F811 — fixtures
    """One member with one Outlook mailbox and one new mail, the flag on."""
    _assert_non_priv(app_engine)
    p = promoted
    h.wipe(p)
    h.switches(monkeypatch)
    monkeypatch.setattr(attachment_ocr, "ocr_enabled", lambda: False)
    owner = f"mia-{uuid.uuid4().hex[:8]}{h.SUFFIX}"
    aid = h.account(p, p.org_a, owner)
    try:
        yield SimpleNamespace(p=p, org=p.org_a, owner=owner, aid=aid,
                              mid=h.mail(p, p.org_a, aid))
    finally:
        h.wipe(p)


def _file(w: Any, name: str, pid: str, **kw: Any) -> str:
    return h.attach(w.p, w.org, w.mid, name, pid=pid, **kw)


async def _queue(w: Any) -> int | None:
    async with h.as_app(w.p, w.org):
        return await job.queue_new_mail(w.aid)


async def _run(w: Any, **kw: Any) -> str | None:
    async with h.as_app(w.p, w.org):
        return await h.run_due(w.org, **kw)


async def _both(w: Any) -> str | None:
    assert await _queue(w) == 1
    return await _run(w)


async def _route(w: Any, attachment_id: str, *, offset: int = 0, ocr: bool = True) -> Any:
    async with h.as_app(w.p, w.org):
        return await att_mod.attachment_text(
            attachment_id, user=h.user(w.owner, w.org), offset=offset, ocr=ocr,
            large_read=True)


def _parse_gives(monkeypatch: Any, *answers: Any) -> list[str]:
    """Each parse answers the next of *answers*, and the last one repeats."""
    left, seen = list(answers), []

    async def _parse(_data: bytes, suffix: str, **_kw: Any) -> Any:
        seen.append(suffix)
        return left.pop(0) if len(left) > 1 else left[0]

    monkeypatch.setattr(attachment_tools, "parse_bounded", _parse)
    monkeypatch.setattr(att_mod, "parse_bounded", _parse)
    return seen


def _read(body: str, *, kind: str = "pdf", total: int = 1, ocr: bool = False,
          stopped: bool = False) -> Extracted:
    return Extracted(text=body, kind=kind, unit="page", read=total, total=total,
                     stopped=stopped, ocr=ocr)


# ── Once ────────────────────────────────────────────────────────────────────


async def test_r8_a_new_mail_with_a_pdf_gets_its_text_once(box, monkeypatch) -> None:
    w = box
    att = _file(w, "PO-1187.pdf", "a1")
    got = h.mailbox(monkeypatch, a1=h.pdf(["Order PO-1187", "Total 5000 INR"]))
    assert await _both(w) == "done"
    row = h.text_row(w.p, att)
    assert (row.status, row.kind, row.pages, row.ocr, row.truncated) == (
        "done", "pdf", 2, False, False)
    assert "Total 5000 INR" in row.text and row.chars == len(row.text)
    assert [row.text[o:o + 8] for o in row.page_offsets] == ["[Page 1]", "[Page 2]"]
    assert str(row.organization_id) == w.org and str(row.account_id) == w.aid
    assert got.calls == ["a1"]

    # A re-sync of the same mail keeps the row of the file, so the text stays.
    part = SimpleNamespace(filename="PO-1187.pdf", mime_type="application/pdf",
                           size_bytes=1000, provider_attachment_id="a1-new",
                           provider_part_id=None, inline=False)
    with w.p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org})
        c.execute(text(ATTACHMENT_UPSERT_BY_ID), {"message_id": w.mid, **attachment_params(part)})
    assert len(h.rows(w.p, "SELECT 1 FROM email_attachments WHERE message_id = "
                      "CAST(:m AS uuid)", m=w.mid)) == 1
    assert await _queue(w) == 0

    # A second run of the job for the same mail reads no byte.
    h.seed(w.p, "INSERT INTO jobs (kind, payload, run_at, dedupe_key, organization_id) "
           "VALUES (:k, CAST(:b AS jsonb), now(), :m, CAST(:o AS uuid))",
           k=job.KIND, b=f'{{"message_id": "{w.mid}"}}', m=w.mid, o=w.org)
    assert await _run(w) == "done"
    assert got.calls == ["a1"]
    assert h.text_row(w.p, att).extracted_at == row.extracted_at


async def test_r8_the_queue_holds_one_job_for_a_mail(box, monkeypatch) -> None:
    w = box
    _file(w, "a.pdf", "a1")
    _file(w, "b.pdf", "a2")
    assert await _queue(w) == 1
    assert await _queue(w) == 0
    jobs = h.live_jobs(w.p, w.mid)
    assert len(jobs) == 1 and jobs[0].payload == {"message_id": w.mid}


_UNREAD_FOLDERS = ("drafts", "draft", "junk", "spam", "trash", "deleted",
                   "Drafts", "JUNK", "SPAM", "TRASH", "Deleted")


async def test_r8_only_new_mail_is_queued(box) -> None:
    """N2: a first import and history mail wait for MIQ-3. A draft, a junk mail
    and a mail in the trash are no new mail, in any case of the folder name."""
    w = box
    older = h.mail(w.p, w.org, w.aid, age=timedelta(hours=25))
    out = [h.mail(w.p, w.org, w.aid, folder=name) for name in _UNREAD_FOLDERS]
    past = h.account(w.p, w.org, f"hana-{uuid.uuid4().hex[:8]}{h.SUFFIX}", history=True)
    history = h.mail(w.p, w.org, past, age=timedelta(hours=5))
    fresh = h.mail(w.p, w.org, past, age=timedelta(hours=1))
    for mid in (older, *out, history, fresh):
        h.attach(w.p, w.org, mid, "a.pdf")
    assert await _queue(w) == 0
    async with h.as_app(w.p, w.org):
        assert await job.queue_new_mail(past) == 1
    assert h.live_jobs(w.p, fresh)
    assert not any(h.live_jobs(w.p, mid) for mid in (older, *out, history))


@pytest.mark.parametrize("folder", ["trash", "SPAM"])
async def test_r8_a_mail_that_moves_to_the_trash_after_the_enqueue_is_not_read(
    box, monkeypatch, folder,
) -> None:
    w = box
    att = _file(w, "a.txt", "a1", mime="text/plain")
    got = h.mailbox(monkeypatch, a1=b"hello")
    assert await _queue(w) == 1
    h.seed(w.p, "UPDATE email_messages SET folder = :f WHERE id = CAST(:m AS uuid)",
           f=folder, m=w.mid)
    assert await _run(w) == "done"
    assert got.calls == [] and h.text_row(w.p, att) is None


# ── The states ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("name", "mime", "size", "reason"), [
    ("logo.png", "image/png", 900, "image"),
    ("scan", "image/jpeg", 900, "image"),
    ("all.zip", "application/zip", 900, "zip"),
    ("tour.mp4", "video/mp4", 900, "unsupported_type"),
    ("call.mp3", "audio/mpeg", 900, "unsupported_type"),
    ("big.pdf", "application/pdf", job.MAX_BYTES + 1, "too_large"),
])
async def test_r8_a_file_that_the_row_refuses_is_skipped_with_no_fetch(
    box, monkeypatch, name, mime, size, reason,
) -> None:
    w = box
    # OCR on: an image still waits for Q-MIQ-3 (N5).
    monkeypatch.setattr(attachment_ocr, "ocr_enabled", lambda: True)
    att = _file(w, name, "a1", mime=mime, size=size)
    got = h.mailbox(monkeypatch)
    assert await _both(w) == "done"
    row = h.text_row(w.p, att)
    assert (row.status, row.reason, row.text, row.size_bytes) == ("skipped", reason, None, None)
    assert reason in job.REASONS and got.calls == []
    assert await _queue(w) == 0, "a skipped file is final"


async def test_r8_a_file_over_25_mb_with_no_stored_size_is_skipped(box, monkeypatch) -> None:
    w = box
    att = _file(w, "a.pdf", "a1", size=None)
    monkeypatch.setattr(job, "MAX_BYTES", 10)
    h.mailbox(monkeypatch, a1=b"%PDF" + b"0" * 20)
    assert await _both(w) == "done"
    assert h.text_row(w.p, att).reason == "too_large"


@pytest.mark.parametrize(("parsed", "reason"), [
    (_read("[Page 1]\nwords", total=job.MAX_PAGES + 1, stopped=True), "too_many_pages"),
    (_read("x" * (job.MAX_CHARS + 1), kind="txt"), "too_much_text"),
    (_read("[Page 1]\n[Page 2]", total=2), "scan_ocr_off"),
    (_read("   ", kind="docx"), "no_text"),
    (attachment_tools._OcrMayRead("Too many fonts."), "scan_ocr_off"),
])
async def test_r8_a_cap_and_a_file_with_no_words(box, monkeypatch, parsed, reason) -> None:
    w = box
    att = _file(w, "a.pdf", "a1")
    h.mailbox(monkeypatch, a1=b"%PDF")
    _parse_gives(monkeypatch, parsed)
    assert await _both(w) == "done"
    row = h.text_row(w.p, att)
    assert (row.status, row.reason, row.text) == ("skipped", reason, None)
    assert reason in job.REASONS and await _queue(w) == 0


@pytest.mark.parametrize("parsed", [
    _read("[Page 1]\nwords", total=job.MAX_PAGES),
    _read("x" * job.MAX_CHARS, kind="txt"),
])
async def test_r8_a_file_at_its_cap_is_stored(box, monkeypatch, parsed) -> None:
    w = box
    att = _file(w, "a.pdf", "a1", size=job.MAX_BYTES)
    h.mailbox(monkeypatch, a1=b"%PDF")
    _parse_gives(monkeypatch, parsed)
    assert await _both(w) == "done"
    assert h.text_row(w.p, att).status == "done"


async def test_r8_a_real_scan_with_ocr_off_and_a_scan_that_ocr_read(box, monkeypatch) -> None:
    w = box
    off = _file(w, "scan.pdf", "a1")
    h.mailbox(monkeypatch, a1=h.pdf(["", ""]), a2=b"%PDF")
    assert await _both(w) == "done"
    assert h.text_row(w.p, off).reason == "scan_ocr_off"

    monkeypatch.setattr(attachment_ocr, "ocr_enabled", lambda: True)
    on = _file(w, "scan-2.pdf", "a2")
    body = f"{attachment_ocr.OCR_MARKER}\n[Page 1]\nTotal 900\n[Page 2]\nThanks"
    _parse_gives(monkeypatch, _read(body, total=2, ocr=True))
    assert await _both(w) == "done"
    row = h.text_row(w.p, on)
    assert (row.status, row.ocr, len(row.page_offsets)) == ("done", True, 2)
    # The route serves it, and the reply drafter (no OCR) does not get it.
    assert "Total 900" in (await _route(w, on)).text
    async with h.as_app(w.p, w.org), att_mod._tenant_session() as db:
        found = SimpleNamespace(id=on, filename="scan-2.pdf", mime_type="application/pdf")
        assert await att_mod._stored_text(db, w.org, found, ocr=False) is None
        assert await att_mod._stored_text(db, w.org, found, ocr=True) is not None


# ── What waits, and what fails ──────────────────────────────────────────────


def _http(status: int) -> httpx.HTTPStatusError:
    req = httpx.Request("GET", "https://mail.example/file")
    return httpx.HTTPStatusError("no", request=req, response=httpx.Response(status, request=req))


async def test_r8_a_busy_reader_waits_and_then_the_text_is_stored(box, monkeypatch) -> None:
    w = box
    att = _file(w, "a.txt", "a1", mime="text/plain")
    h.mailbox(monkeypatch, a1=b"hello")
    _parse_gives(monkeypatch, attachment_tools._BUSY, ReaderBusy("later"),
                 _read("hello", kind="txt"))
    assert await _both(w) == "retry"
    assert h.text_row(w.p, att) is None
    # The job of the mail waits in the queue, so no cycle adds a second one.
    assert await _queue(w) == 0 and len(h.live_jobs(w.p, w.mid)) == 1
    assert await _run(w) is None, "the backoff holds"
    later = datetime.now(UTC) + timedelta(hours=2)
    assert await _run(w, now=later) == "retry"
    assert await _run(w, now=later + timedelta(hours=2)) == "done"
    assert h.text_row(w.p, att).text == "hello"


@pytest.mark.parametrize("fault", [
    _http(429), _http(401), _http(503), httpx.ReadTimeout("slow")])
async def test_r8_a_fault_that_passes_is_never_a_failure(box, monkeypatch, fault) -> None:
    w = box
    att = _file(w, "a.txt", "a1", mime="text/plain")
    h.mailbox(monkeypatch, a1=fault)
    assert await _both(w) == "retry"
    assert h.text_row(w.p, att) is None


async def test_r8_a_refused_sign_in_waits_and_stops_the_run(box, monkeypatch) -> None:
    w = box
    first, second = _file(w, "a.txt", "a1"), _file(w, "b.txt", "a2")
    got = h.mailbox(monkeypatch)
    got.signed_in = False
    assert await _both(w) == "retry"
    assert got.calls == [] and not h.text_row(w.p, first) and not h.text_row(w.p, second)


@pytest.mark.parametrize("fault", [
    _http(404), ProviderFileRefused("moved", "I did not find this mail.")])
async def test_r8_a_file_that_is_gone_is_final_on_its_last_try_only(
    box, monkeypatch, fault,
) -> None:
    w = box
    gone, here = _file(w, "a.txt", "a1"), _file(w, "b.txt", "a2")
    h.mailbox(monkeypatch, a1=fault, a2=b"still here")
    seen = []
    for _ in range(job.MAX_TRIES):
        assert await _both(w) == "done"
        row = h.text_row(w.p, gone)
        seen.append((row.status, row.error_class, row.reason))
    assert seen == [("failed", "gone", None), ("failed", "gone", None),
                    ("skipped", None, "gone")]
    assert await _queue(w) == 0
    assert h.text_row(w.p, here).text.strip() == "still here"


async def test_r8_a_file_that_moved_is_read_with_its_new_provider_id(box, monkeypatch) -> None:
    w = box
    att = _file(w, "a.txt", "a1", mime="text/plain")
    h.mailbox(monkeypatch, a1=_http(404), a2=b"moved here")
    assert await _both(w) == "done"
    h.seed(w.p, "UPDATE email_attachments SET provider_attachment_id = 'a2' "
           "WHERE id = CAST(:a AS uuid)", a=att)
    assert await _both(w) == "done"
    row = h.text_row(w.p, att)
    assert (row.status, row.error_class, row.text.strip()) == ("done", None, "moved here")


async def test_r8_a_fault_of_the_database_in_the_fetch_costs_no_try(box, monkeypatch) -> None:
    w = box
    att = _file(w, "a.txt", "a1", mime="text/plain")
    refused = type("TooManyConnectionsError", (Exception,), {"__module__": "asyncpg"})
    h.mailbox(monkeypatch, a1=refused("too many clients"))
    assert await _both(w) == "retry"
    assert h.text_row(w.p, att) is None


async def test_r8_a_file_that_fails_gets_three_tries(box, monkeypatch) -> None:
    w = box
    att = _file(w, "a.pdf", "a1")
    h.mailbox(monkeypatch, a1=b"%PDF")
    _parse_gives(monkeypatch, "This file has a password.", ReaderStopped("ended"))
    seen = []
    for _ in range(job.MAX_TRIES):
        assert await _both(w) == "done"
        row = h.text_row(w.p, att)
        seen.append((row.status, row.error_class, row.tries))
    assert seen == [("failed", "reader_refused", 1), ("failed", "reader_stopped", 2),
                    ("failed", "reader_stopped", 3)]
    assert await _queue(w) == 0


async def test_r8_a_slow_file_is_a_refusal_with_one_try(box, monkeypatch) -> None:
    """The kind of MIQ-9r changes nothing here: the class and the try of before."""
    w = box
    att = _file(w, "a.pdf", "a1")
    h.mailbox(monkeypatch, a1=b"%PDF")
    _parse_gives(monkeypatch, ReaderGaveUp("Reading this file took too long, so I stopped."))
    assert await _both(w) == "done"
    row = h.text_row(w.p, att)
    assert (row.status, row.error_class, row.tries) == ("failed", "reader_refused", 1)


async def test_r8_a_file_that_failed_once_is_stored_on_the_next_try(box, monkeypatch) -> None:
    w = box
    att = _file(w, "a.pdf", "a1")
    h.mailbox(monkeypatch, a1=b"%PDF")
    _parse_gives(monkeypatch, "It took too long.", _read("[Page 1]\nnow it reads"))
    assert await _both(w) == "done"
    assert await _both(w) == "done"
    row = h.text_row(w.p, att)
    assert (row.status, row.error_class, row.tries) == ("done", None, 1)


async def test_r8_a_slow_file_counts_a_try_and_leaves_the_rest(box, monkeypatch) -> None:
    w = box
    slow, rest = _file(w, "a.txt", "a1"), _file(w, "b.txt", "a2")
    got = h.mailbox(monkeypatch, a1=b"one", a2=b"two")
    monkeypatch.setattr(job, "RUN_BUDGET_S", 0.2)
    monkeypatch.setattr(job, "PARSE_MIN_S", 0.0)

    async def _never(*_a: Any, **_k: Any) -> Any:
        await asyncio.sleep(30)

    monkeypatch.setattr(attachment_tools, "parse_bounded", _never)
    assert await _both(w) == "done"
    assert (h.text_row(w.p, slow).error_class, h.text_row(w.p, slow).tries) == ("slow", 1)
    assert h.text_row(w.p, rest) is None and got.calls == ["a1"]
    # The next cycle queues the mail again, and the file with no try goes first.
    monkeypatch.setattr(job, "RUN_BUDGET_S", 200.0)
    _parse_gives(monkeypatch, _read("two", kind="txt"))
    assert await _both(w) == "done"
    assert got.calls == ["a1", "a2", "a1"]


async def test_r8_a_mailbox_at_its_limit_gets_no_row_and_no_job(box, monkeypatch) -> None:
    w = box
    att = _file(w, "a.txt", "a1", mime="text/plain")
    got = h.mailbox(monkeypatch, a1=b"hello")
    assert await _queue(w) == 1
    full = "UPDATE email_accounts SET stored_bytes = :b WHERE id = CAST(:a AS uuid)"
    h.seed(w.p, full, b=storage.storage_limit_bytes(), a=w.aid)
    assert await _run(w) == "done"
    assert h.text_row(w.p, att) is None and got.calls == []
    assert await _queue(w) == 0
    # The mailbox that fills up during the read gets no row too.
    h.seed(w.p, full, b=0, a=w.aid)
    assert await _queue(w) == 1

    async def _fills(*_a: Any, **_k: Any) -> Any:
        await asyncio.to_thread(h.seed, w.p, full, b=storage.storage_limit_bytes(), a=w.aid)
        return _read("hello", kind="txt")

    monkeypatch.setattr(attachment_tools, "parse_bounded", _fills)
    assert await _run(w) == "done"
    assert got.calls == ["a1"] and h.text_row(w.p, att) is None


async def test_r8_the_meter_counts_the_stored_text(box) -> None:
    w = box
    att = _file(w, "a.pdf", "a1")
    async with h.as_app(w.p, w.org):
        async with att_mod._tenant_session() as db:
            before = await storage.measure_stored_bytes(db, w.aid)
        body = "".join(uuid.uuid4().hex for _ in range(2000))
        await job._save(SimpleNamespace(id=att, account_id=w.aid),
                        job._Result("done", kind="pdf", text=body, page_offsets=(0,)))
        async with att_mod._tenant_session() as db:
            after = await storage.measure_stored_bytes(db, w.aid)
    # Random hex compresses to half of its size, at best.
    assert after - before >= len(body) // 2


# ── Dark ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("orgs", "queue_on"), [("", True), ("*", False), ("other", True)])
async def test_r8_a_switch_that_is_off_opens_no_session(
    box, monkeypatch, orgs, queue_on,
) -> None:
    w = box
    _file(w, "a.pdf", "a1")
    h.switches(monkeypatch, orgs=orgs, queue_on=queue_on)

    def _boom(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the hook opened a session")

    monkeypatch.setattr(job, "_tenant_session", _boom)
    assert await _queue(w) is None
    token = bind_tenant(w.org)
    try:
        if orgs != "*":  # the route sends no SQL on the table either
            row = SimpleNamespace(id=str(uuid.uuid4()))
            assert await att_mod._stored_text(object(), w.org, row, ocr=True) is None
    finally:
        release_tenant(token)
    assert not h.live_jobs(w.p, w.mid)


async def test_r8_a_flag_that_goes_off_ends_the_queued_job(box, monkeypatch) -> None:
    w = box
    att = _file(w, "a.pdf", "a1")
    got = h.mailbox(monkeypatch, a1=b"%PDF")
    assert await _queue(w) == 1
    h.switches(monkeypatch, orgs="")
    assert await _run(w) == "done"
    assert got.calls == [] and h.text_row(w.p, att) is None


# ── The read ────────────────────────────────────────────────────────────────


def _no_provider(monkeypatch: Any) -> list[str]:
    """The provider dance of the route. Each use is on the list."""
    used: list[str] = []

    async def _signs_in() -> bool:
        used.append("provider")
        return True

    async def _bytes(_mail: str, _pid: str) -> bytes:
        return b"live bytes"

    put_provider(monkeypatch, SimpleNamespace(get_attachment=_bytes, authenticate=_signs_in))
    return used


def _put(w: Any, att: str, **cols: Any) -> None:
    row = {"status": "done", "text": None, "kind": "pdf", "reason": None,
           "error_class": None, "tries": 0, "truncated": False, **cols}
    h.seed(w.p, "INSERT INTO email_attachment_texts (organization_id, account_id, "
           "message_id, attachment_id, status, text, kind, reason, error_class, tries, "
           "truncated) VALUES (CAST(:o AS uuid), CAST(:a AS uuid), CAST(:m AS uuid), "
           "CAST(:f AS uuid), :status, :text, :kind, :reason, :error_class, :tries, "
           ":truncated)", o=w.org, a=w.aid, m=w.mid, f=att, **row)


async def test_r8_a_done_row_answers_with_no_provider_call(box, monkeypatch) -> None:
    w = box
    # 20 MB: the live read refuses it at 15 MB, and the stored text answers.
    att = _file(w, "a.pdf", "a1", size=20 * 1024 * 1024)
    body = "a" * 48_000 + "b" * 48_000 + "end"
    _put(w, att, text=body)
    used = _no_provider(monkeypatch)
    first = await _route(w, att)
    assert (first.kind, first.chars, first.offset, first.next_offset) == (
        "pdf", len(body), 0, 48_000)
    second = await _route(w, att, offset=first.next_offset)
    last = await _route(w, att, offset=second.next_offset)
    assert first.text + second.text + last.text == body
    assert last.next_offset is None and last.truncated is False
    assert used == []


@pytest.mark.parametrize("cols", [
    {"status": "skipped", "reason": "too_much_text"},
    {"status": "failed", "error_class": "slow", "tries": 3},
    {"text": "the first part", "truncated": True}])
async def test_r8_a_row_that_is_not_whole_reads_live(box, monkeypatch, cols) -> None:
    """N3: a file of 401,000 characters is readable today, and it stays so. A
    text that the clock of the reader cut never hides the rest of the file."""
    w = box
    att = _file(w, "a.txt", "a1", mime="text/plain")
    _put(w, att, **cols)
    used = _no_provider(monkeypatch)
    _parse_gives(monkeypatch, _read("y" * 401_000, kind="txt"))
    got = await _route(w, att, ocr=False)
    assert used == ["provider"] and got.chars == 401_000


async def test_r8_a_file_of_another_member_is_404_with_a_stored_text(box, monkeypatch) -> None:
    w = box
    att = _file(w, "a.pdf", "a1")
    _put(w, att, text="[Page 1]\nprivate")
    used = _no_provider(monkeypatch)
    async with h.as_app(w.p, w.org):
        with pytest.raises(HTTPException) as err:
            await att_mod.attachment_text(
                att, user=h.user(f"noah{h.SUFFIX}", w.org), offset=0, ocr=True)
    assert err.value.status_code == 404 and used == []


# ── The fetch and the settle ────────────────────────────────────────────────


async def test_r8_a_token_that_rotated_is_kept_with_no_session_across_the_fetch(
    box, monkeypatch,
) -> None:
    w = box
    _file(w, "a.txt", "a1", mime="text/plain")
    got = h.mailbox(monkeypatch, a1=b"hello")
    got.dirty = True
    real = attachment_tools.parse_bounded

    async def _parse(*a: Any, **kw: Any) -> Any:
        assert got.open_sessions == 0, "a session is open across the parse"
        return await real(*a, **kw)

    monkeypatch.setattr(attachment_tools, "parse_bounded", _parse)
    assert await _both(w) == "done"
    creds = h.rows(w.p, "SELECT credentials_encrypted FROM email_accounts "
                   "WHERE id = CAST(:a AS uuid)", a=w.aid)[0][0]
    assert creds.startswith("sealed:") and "rotated" in creds


async def test_r8_an_imap_file_reads_the_mail_after_the_session_closed(box, monkeypatch) -> None:
    w = box
    from gateway.routes.email.transport import imap_files

    aid = h.account(w.p, w.org, f"ira-{uuid.uuid4().hex[:8]}{h.SUFFIX}", provider="imap")
    mid = h.mail(w.p, w.org, aid)
    att = h.attach(w.p, w.org, mid, "a.txt", mime="text/plain", pid="p1")
    got = h.mailbox(monkeypatch)

    async def _prepare(_db: Any, row: Any, **_kw: Any) -> Any:
        assert got.open_sessions == 1
        return imap_files.PendingRead(None, aid, "p", mid, None, [], w.org, "ira")

    async def _mail(pending: Any) -> Any:
        assert got.open_sessions == 0, "a session is open across the mail server"
        assert pending.keep_s == imap_files.BACKGROUND_KEEP_S
        return SimpleNamespace(files={att: b"from imap"})

    monkeypatch.setattr(imap_files, "prepare", _prepare)
    monkeypatch.setattr(imap_files, "read_mail", _mail)
    async with h.as_app(w.p, w.org):
        assert await job.queue_new_mail(aid) == 1
        assert await h.run_due(w.org) == "done"
    assert h.text_row(w.p, att).text.strip() == "from imap"


async def test_r8_an_error_of_a_run_keeps_no_text_of_the_file(box, monkeypatch) -> None:
    w = box
    _file(w, "a.txt", "a1", mime="text/plain")
    h.mailbox(monkeypatch, a1=b"hello")
    _parse_gives(monkeypatch, _read("secret order 77", kind="txt"))
    monkeypatch.setattr(job, "VERSION", 99_999)  # over SMALLINT: the write fails
    assert await _both(w) == "retry"
    error = h.live_jobs(w.p, w.mid)[0].last_error
    assert error.startswith("StoreFailed: ") and "secret" not in error


async def test_r8_a_job_of_a_mail_that_went_or_a_bad_payload_ends(box) -> None:
    w = box
    for body in (f'{{"message_id": "{uuid.uuid4()}"}}', "{}"):
        h.seed(w.p, "INSERT INTO jobs (kind, payload, run_at, organization_id) "
               "VALUES (:k, CAST(:b AS jsonb), now(), CAST(:o AS uuid))",
               k=job.KIND, b=body, o=w.org)
    assert sorted([await _run(w), await _run(w)]) == ["done", "failed"]
    assert await _run(w) is None


def test_the_page_offsets_follow_the_sequence() -> None:
    """The text of a page can hold a line that looks like a head."""
    body = "[Page 1]\nsee [Page 2] there\n[Page 7]\nx\n[Page 2]\n[Page 3]\ny"
    got = job.page_offsets(body)
    assert [body[o:].split("\n")[0] for o in got] == ["[Page 1]", "[Page 2]", "[Page 3]"]
    assert got[1] == body.index("\n[Page 2]\n") + 1
    assert job.page_offsets("no head") == ()


async def test_the_sync_cycle_calls_the_hook_and_survives_its_error(monkeypatch) -> None:
    """The one wiring of the producer: the gateway registers it, and the cycle
    of a mailbox runs it. An error of it never stops the cycle."""
    import inspect

    from email_ingestion import scheduler
    from gateway.routes.email import scheduler_hooks

    seen: dict[str, Any] = {}
    monkeypatch.setattr(
        scheduler_hooks, "register_post_sync_hooks", lambda **kw: seen.update(kw))
    scheduler_hooks.register_email_post_sync_hooks()
    assert seen["store_attachment_texts"] is job.queue_new_mail
    calls: list[str] = []

    async def _fails(account_id: str) -> None:
        calls.append(account_id)
        raise RuntimeError("no")

    await scheduler._run_attachment_text_hook(
        SimpleNamespace(store_attachment_texts=_fails), "acct")
    assert calls == ["acct"]
    assert "_run_attachment_text_hook(hooks, account_id)" in inspect.getsource(scheduler)
