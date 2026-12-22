"""R8 — MIQ-2 (task 5656): the "find in a file" class of the mail measurement,
with a NEW reader over the stored text.

The reader of ``test_mail_intel_baseline_r8.py`` names no file, so the class
``file`` scores 0 there by construction. This reader takes the top 5 mails of
the keyword search, and it reads the stored text of their files. It answers ONE
page: the page with the most of the words of the question. The fixture, the
questions and the scorer are those of ``evals/search_company/mail_intel.py``,
with no change.

⚠️ **The search differs from the baseline in one flag.** It sends the default of
the route, as ``query_inbox`` does: when no mail holds every word, the route
searches for any word. The baseline sends ``broaden=False``. With that value the
search finds no mail for these questions, because the total of an order is only
in its file. Then the number is 0. So the number of this class is bound by the
MAIL search, which does not read the stored text. MIQ-4 and MIQ-5 change that.

The job of MIQ-2 writes the text, from real PDFs. A scan of the fixture is a PDF
with no words, and the test turns OCR off, because the OCR child needs a newer
kernel than some machines have. So a scan never scores here. The gain gates the
FLIP of ``EMAIL_ATTACHMENT_TEXT_ORGS`` (R-MIQ-1), so this test holds a floor only.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``. Run it with ``-s`` to read
the number.
"""
from __future__ import annotations

import re
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from acb_skills import attachment_ocr
from gateway.routes.email.transport import attachment_texts as job
from gateway.routes.email.transport import search as search_mod
from sqlalchemy import text

from evals.search_company import mail_intel as mi
from tests.unit import _miq_mail_files as h
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mail_intel_baseline_r8 import _SEARCH, seeded  # noqa: F401

pytestmark = _DB_GATE

_STORED_SQL = text(
    "SELECT em.provider_message_id AS mail, ea.provider_attachment_id AS file, t.text, "
    "t.page_offsets FROM email_attachment_texts t "
    "JOIN email_attachments ea ON ea.id = t.attachment_id "
    "JOIN email_messages em ON em.id = t.message_id "
    "WHERE em.provider_message_id = ANY(:mails) AND t.status = 'done'")


def _best_page(words: str, mails: list[str], stored: list[Any]) -> tuple[tuple[str, int], ...]:
    """The one page with the most words of the question. A tie goes to the mail
    that the search ranked first, then to the first page."""
    want = set(words.lower().split())
    best: tuple[int, tuple[str, int]] | None = None
    for row in sorted(stored, key=lambda r: mails.index(r.mail)):
        ends = [*row.page_offsets[1:], len(row.text)]
        for no, (start, end) in enumerate(zip(row.page_offsets, ends, strict=True), 1):
            hits = len(want & set(re.findall(r"\w+", row.text[start:end].lower())))
            if hits and (best is None or hits > best[0]):
                best = (hits, (row.file, no))
    return (best[1],) if best else ()


async def test_r8_the_stored_text_finds_a_file_and_its_page(seeded, monkeypatch) -> None:  # noqa: F811
    p, fx, owner = seeded
    h.switches(monkeypatch)
    monkeypatch.setattr(attachment_ocr, "ocr_enabled", lambda: False)
    questions = [q for q in fx.questions if q.cls == "file"]
    answers: dict[str, mi.Answer] = {}
    found: dict[str, list[str]] = {}
    async with h.as_app(p, p.org_a):
        for q in questions:
            res = await search_mod.search_messages(
                user=h.user(owner, p.org_a),
                **{**_SEARCH, "q": q.keywords, "broaden": None})
            found[q.id] = [str(e["provider_message_id"]) for e in res["emails"]]
        # The job stores the files of the mails that the search found.
        h.mailbox(monkeypatch, **{
            f.key: h.pdf(["" if f.scan else line for line in f.pages]) for f in fx.files})
        keys = sorted({k for mails in found.values() for k in mails})
        ids = h.rows(p, "SELECT DISTINCT em.id FROM email_messages em JOIN "
                     "email_attachments ea ON ea.message_id = em.id JOIN email_accounts a "
                     "ON a.id = em.account_id WHERE a.user_id = :u AND "
                     "em.provider_message_id = ANY(:k)", u=owner, k=keys)
        for row in ids:
            assert await job._read_mail(str(row.id)) is None
        async with tenant_session(p.org_a) as db:
            for q in questions:
                stored = (await db.execute(_STORED_SQL, {"mails": found[q.id]})).fetchall()
                answers[q.id] = mi.Answer(
                    mails=tuple(found[q.id]),
                    files=_best_page(q.keywords, found[q.id], list(stored)))
    got = mi.score(fx, answers).per_class["file"]
    files = {f.key: f for f in fx.files}
    where = {f.key: m.key for m in fx.mails for f in (files[k] for k in m.files)}
    in_top = sum(where[q.gold_file[0]] in found[q.id] for q in questions)
    scans = sum(files[q.gold_file[0]].scan for q in questions)
    print(f"\nMIQ-2 file class: {got:.3f} of 1.0 (baseline 0.0 by construction). "
          f"{len(questions)} questions, the mail in the top 5 for {in_top}, "
          f"{scans} gold file(s) are scans with OCR off.")
    # A floor, not a quality bar: the stored text names at least one right page.
    assert got > 0
