"""A full-text mail list pages first, and counts only when it must (task 5808).

Production, 2026-12-09: on a mailbox of 56k mails a full-text read tested every
row, because FORCE RLS gives the app role no index for ``@@``. The COUNT and the
page took about 20 s each, so the chat's query_inbox timed out at 30 s. The page
of a full-text read now runs first, and a page that is not full gives the total.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from gateway.routes import email as m
from gateway.routes.email.transport.messages import total_from_page

from tests.unit._email_fakes import bind_db

ACCOUNT = "a0000000-0000-4000-8000-000000000001"


def test_total_from_page() -> None:
    assert total_from_page(0, 50, 0) == 0
    assert total_from_page(0, 50, 7) == 7
    assert total_from_page(100, 50, 3) == 103
    # A full page, or an empty later page, cannot say the total.
    assert total_from_page(0, 50, 50) is None
    assert total_from_page(50, 50, 0) is None


async def _run(**kw):
    captured: list[str] = []

    async def fake_execute(stmt, params=None):
        captured.append(" ".join(str(stmt).split()))
        r = MagicMock()
        r.scalar.return_value = 0
        r.fetchall.return_value = []
        return r

    db = AsyncMock()
    db.execute.side_effect = fake_execute
    args = dict(
        account_id=ACCOUNT, folder="all", label=None, query=None, thread_id=None,
        received_after=None, received_before=None, is_read=None, is_starred=None,
        has_attachments=None, importance=None, from_email=None, sender_category=None,
        sort="newest", collapse=False, page=1, page_size=15,
        user=SimpleNamespace(email="u@example.com"),
    )
    args.update(kw)
    with patch.object(m.transport.messages, "_tenant_session", bind_db(db)):
        resp = await m.list_messages(**args)
    counts = [s for s in captured if s.startswith("SELECT COUNT(")]
    pages = [s for s in captured if "LIMIT :limit OFFSET :offset" in s]
    return resp, counts, pages, captured


async def test_a_full_text_read_with_a_short_page_runs_no_count() -> None:
    resp, counts, pages, _ = await _run(query="injector blades")
    assert pages, "the page ran"
    assert counts == [], "the page gave the total, so no second scan"
    assert resp["total"] == 0


async def test_a_full_text_read_on_a_later_empty_page_still_counts() -> None:
    resp, counts, pages, captured = await _run(query="injector blades", page=3)
    assert pages and counts
    # The page runs first, then the count.
    assert captured.index(pages[0]) < captured.index(counts[0])
    assert resp["total"] == 0


async def test_a_read_with_no_text_keeps_the_count_first() -> None:
    _, counts, pages, captured = await _run(query=None)
    assert counts and pages
    assert captured.index(counts[0]) < captured.index(pages[0])


async def test_the_near_sender_retry_keeps_the_count_first() -> None:
    _, counts, pages, captured = await _run(
        query="blades", from_email="ullenberg", near_sender=True,
    )
    assert counts and pages
    assert captured.index(counts[0]) < captured.index(pages[0])
