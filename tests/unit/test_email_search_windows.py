"""A chat full-text mail read goes in windows of received_at (FS-2, task 5829).

Production, 2026-12-09: on a mailbox of 56k mails one full-text page tested
every row (about 19 s cold), because FORCE RLS gives ``@@`` no index. The read
now goes in windows of ``received_at``, newest first, which the index serves.
It stops on a full page or at a time budget, and a partial read says so.

Hermetic: the loop with a fake clock, the flag, the SQL of the route and the
words of ``query_inbox``. The real Postgres half is
``test_email_search_windows_r8.py``.

Mutations this file catches (R7):

* a window starts after the budget -> ``test_no_window_starts_after_the_budget``;
* the loop does not stop on a full page -> ``test_the_loop_stops_on_a_full_page``;
* a partial total reads as exact -> ``test_a_partial_read_says_at_least``;
* the Mail UI list takes the path -> ``test_a_read_without_the_budget_keeps_the_old_path``;
* the flag off still takes the path -> ``test_the_flag_off_keeps_the_old_path``.
"""
from __future__ import annotations

import asyncio
import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from acb_common import get_settings
from gateway.routes import email as m
from gateway.routes.email.transport import windows as w

from tests.unit._email_fakes import bind_db

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
ACCOUNT = "a0000000-0000-4000-8000-000000000001"
ORG = "0b0b0b0b-0000-4000-8000-000000000001"


class Clock:
    """A clock that moves only when a window runs."""

    def __init__(self, step: float) -> None:
        self.now, self.step = 0.0, step

    def __call__(self) -> float:
        return self.now


def _runner(clock: Clock, data: list[list[str]], seen: list[tuple[w.Window, int]]):
    """A window reader: the rows of window k are ``data[k]``, cut to *n*."""
    async def run(window: w.Window, n: int) -> list[str]:
        seen.append((window, n))
        clock.now += clock.step
        return data[len(seen) - 1][:n]

    return run


def test_the_windows_are_30_90_365_days_then_the_rest() -> None:
    wins = w.make_windows(NOW)
    assert [(x.lower, x.upper, x.final) for x in wins] == [
        (NOW - timedelta(days=30), None, False),
        (NOW - timedelta(days=90), NOW - timedelta(days=30), False),
        (NOW - timedelta(days=365), NOW - timedelta(days=90), False),
        (None, NOW - timedelta(days=365), True),
    ]


async def test_the_windows_join_in_order_and_the_last_one_says_the_whole_mailbox() -> None:
    clock, seen = Clock(0.1), []
    run = _runner(clock, [["a", "b"], [], ["c"], ["d", "e"]], seen)
    got = await w.read_windows(run, target=50, budget_s=12, now=NOW, clock=clock)
    assert got.rows == ["a", "b", "c", "d", "e"]
    assert got.exhausted is True and got.searched_back_to is None
    assert got.windows_run == 4
    # Each window asks only for the rows that the page still needs.
    assert [n for _, n in seen] == [51, 49, 49, 48]


async def test_the_loop_stops_on_a_full_page() -> None:
    clock, seen = Clock(0.1), []
    run = _runner(clock, [["a", "b", "c", "d"], ["x"], ["y"], ["z"]], seen)
    got = await w.read_windows(run, target=3, budget_s=12, now=NOW, clock=clock)
    assert got.rows == ["a", "b", "c"], "the row past the page is dropped"
    assert len(seen) == 1, "a full first window reads no older window"
    assert got.exhausted is False and got.more is True and got.searched_back_to is None


async def test_a_page_that_holds_exactly_the_matches_is_exact() -> None:
    clock, seen = Clock(0.1), []
    run = _runner(clock, [["a", "b"], [], ["c"], []], seen)
    got = await w.read_windows(run, target=3, budget_s=12, now=NOW, clock=clock)
    assert got.rows == ["a", "b", "c"]
    assert got.exhausted is True and got.more is False


async def test_the_loop_stops_on_a_full_page_in_a_later_window() -> None:
    clock, seen = Clock(0.1), []
    run = _runner(clock, [["a"], ["b", "c", "d"], ["x"], ["y"]], seen)
    got = await w.read_windows(run, target=3, budget_s=12, now=NOW, clock=clock)
    assert got.rows == ["a", "b", "c"] and len(seen) == 2


async def test_no_window_starts_after_the_budget() -> None:
    # Each window takes 5 s of a 12 s budget: three start (0, 5, 10), a fourth would at 15.
    clock, seen = Clock(5.0), []
    run = _runner(clock, [["a"], ["b"], ["c"], ["d"]], seen)
    got = await w.read_windows(run, target=50, budget_s=12, now=NOW, clock=clock)
    assert len(seen) == 3, "the fourth window must not start"
    assert got.rows == ["a", "b", "c"]
    assert got.exhausted is False
    # The oldest window that was read in full began 365 days back.
    assert got.searched_back_to == NOW - timedelta(days=365)


async def test_a_budget_that_ends_after_the_first_window_names_its_date() -> None:
    clock, seen = Clock(13.0), []
    run = _runner(clock, [["a"], ["b"]], seen)
    got = await w.read_windows(run, target=50, budget_s=12, now=NOW, clock=clock)
    assert len(seen) == 1 and got.searched_back_to == NOW - timedelta(days=30)


async def test_a_window_that_the_database_cancels_ends_the_read_as_partial() -> None:
    calls = 0

    async def run(window: w.Window, n: int) -> list[str]:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise w.WindowCancelled
        return ["a"]

    got = await w.read_windows(run, target=50, budget_s=12, now=NOW)
    assert got.rows == ["a"] and got.exhausted is False
    assert got.searched_back_to == NOW - timedelta(days=30)


def test_the_budget_is_held_between_its_bounds() -> None:
    assert w.clamp_budget_ms(1) == w.BUDGET_MIN_MS
    assert w.clamp_budget_ms(12000) == 12000
    assert w.clamp_budget_ms(10**9) == w.BUDGET_MAX_MS


# ── The flag ────────────────────────────────────────────────────────────────

def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "mail_search_windows_orgs", value, raising=False)


def test_the_flag_default_is_empty() -> None:
    from acb_common.settings import Settings

    assert Settings.model_fields["mail_search_windows_orgs"].default == ""


def test_the_flag_allows_a_listed_org_only(monkeypatch: pytest.MonkeyPatch) -> None:
    _flag(monkeypatch, "")
    assert w.windows_allowed(ORG) is False
    _flag(monkeypatch, f" {ORG.upper()} ")
    assert w.windows_allowed(ORG) is True
    assert w.windows_allowed("another") is False
    assert w.windows_allowed(None) is False
    _flag(monkeypatch, "*")
    assert w.windows_allowed(ORG) is True
    assert w.windows_allowed(None) is False


# ── The route ───────────────────────────────────────────────────────────────

class _Savepoint:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *exc: object) -> bool:
        return False


async def _list(rows_per_call: list[list[object]], *, delay: float = 0.0, **kw):
    """Run list_messages on a fake db. Each page or window read pops the next
    list of rows. Returns the answer and the statements."""
    captured: list[tuple[str, dict]] = []
    pending = list(rows_per_call)

    async def fake_execute(stmt, params=None):
        sql = " ".join(str(stmt).split())
        captured.append((sql, dict(params or {})))
        r = MagicMock()
        r.scalar.return_value = 0
        if "FROM email_messages" in sql and "COUNT" not in sql and "LIMIT" in sql:
            r.fetchall.return_value = pending.pop(0) if pending else []
            await asyncio.sleep(delay)
        else:
            r.fetchall.return_value = []
        return r

    db = AsyncMock()
    db.execute.side_effect = fake_execute
    db.begin_nested = MagicMock(side_effect=lambda: _Savepoint())
    args = dict(
        account_id=ACCOUNT, folder="all", label=None, query="injector", thread_id=None,
        received_after=None, received_before=None, is_read=None, is_starred=None,
        has_attachments=None, importance=None, from_email=None, sender_category=None,
        sort="newest", collapse=False, page=1, page_size=3,
        user=SimpleNamespace(email="u@example.com", organization_id=ORG),
    )
    args.update(kw)
    with patch.object(m.transport.messages, "_tenant_session", bind_db(db)):
        resp = await m.list_messages(**args)
    return resp, captured


def _row(i: int, received: datetime):
    return SimpleNamespace(
        id=f"00000000-0000-4000-8000-{i:012d}", provider_message_id=f"p{i}",
        thread_id=None, account_id=ACCOUNT, folder="inbox", labels=[],
        from_address={"email": "a@b.io"}, to_addresses=[], cc_addresses=[],
        bcc_addresses=[], subject=f"s{i}", body_text="", body_html=None, snippet="",
        has_attachments=False, is_read=True, is_starred=False, is_flagged=False,
        importance=None, categories=[], received_at=received, synced_at=received,
        snoozed_until=None)


def _windowed_sql(captured):
    return [(s, p) for s, p in captured if "LIMIT :limit" in s and "received_at >=" in s]


async def test_a_flagged_chat_read_runs_windows_newest_first_and_no_count(monkeypatch) -> None:
    _flag(monkeypatch, "*")
    # Window 1 finds one row, window 2 finds two: the page of 3 is full.
    resp, captured = await _list(
        [[_row(1, NOW)], [_row(2, NOW - timedelta(days=40)), _row(3, NOW - timedelta(days=50)),
                          _row(4, NOW - timedelta(days=60))]],
        newest_first_budget_ms=12000)
    sql = _windowed_sql(captured)
    assert len(sql) == 2
    assert "ORDER BY em.received_at DESC NULLS LAST, em.id DESC" in sql[0][0]
    assert "w_lo" in sql[0][1] and "w_hi" not in sql[0][1]
    assert "w_lo" in sql[1][1] and "w_hi" in sql[1][1]
    assert sql[1][1]["limit"] == 3, "the second window asks for the rows still needed, and one more"
    assert not [s for s, _ in captured if s.startswith("SELECT COUNT(")]
    assert [e["subject"] for e in resp["emails"]] == ["s1", "s2", "s3"]
    assert resp["total_exact"] is False
    assert resp["total"] == 3
    assert "windows_run" not in resp


async def test_a_partial_read_says_at_least(monkeypatch) -> None:
    _flag(monkeypatch, "*")
    # Each window read takes longer than the least budget (1 s), so the
    # budget ends after the first window.
    resp, _ = await _list([[_row(1, NOW)]], newest_first_budget_ms=1, delay=1.1)
    assert resp["total_exact"] is False
    assert resp["total"] == 1, "at least the rows that it read"
    assert resp["searched_back_to"] is not None
    assert len(resp["searched_back_to"]) == 10


async def test_a_whole_mailbox_read_is_exact_with_no_date(monkeypatch) -> None:
    _flag(monkeypatch, "*")
    resp, captured = await _list([[_row(1, NOW)], [], [], []], newest_first_budget_ms=12000)
    assert resp["total_exact"] is True
    assert resp["total"] == 1
    assert resp["searched_back_to"] is None
    assert len(_windowed_sql(captured)) == 3 and any(
        "received_at IS NULL" in s for s, _ in captured)


async def test_a_later_page_slices_the_collected_rows(monkeypatch) -> None:
    _flag(monkeypatch, "*")
    rows = [_row(i, NOW - timedelta(days=i)) for i in range(1, 6)]
    resp, captured = await _list([rows[:5]], newest_first_budget_ms=12000, page=2)
    assert [e["subject"] for e in resp["emails"]] == ["s4", "s5"]
    assert _windowed_sql(captured)[0][1]["limit"] == 7, "offset plus the page size, and one more"


async def test_the_flag_off_keeps_the_old_path(monkeypatch) -> None:
    _flag(monkeypatch, "")
    resp, captured = await _list([[]], newest_first_budget_ms=12000)
    assert not _windowed_sql(captured)
    assert "total_exact" not in resp and "searched_back_to" not in resp


async def test_a_read_without_the_budget_keeps_the_old_path(monkeypatch) -> None:
    _flag(monkeypatch, "*")
    resp, captured = await _list([[]])
    assert not _windowed_sql(captured)
    assert "total_exact" not in resp


@pytest.mark.parametrize("kw", [
    {"sort": "oldest"}, {"sort": "importance"}, {"collapse": True},
    {"thread_id": "t1"}, {"query": None},
])
async def test_another_read_keeps_the_old_path(monkeypatch, kw) -> None:
    _flag(monkeypatch, "*")
    resp, captured = await _list([[]], newest_first_budget_ms=12000, **kw)
    assert not _windowed_sql(captured)
    assert "total_exact" not in resp


async def test_the_near_sender_retry_keeps_the_old_path(monkeypatch) -> None:
    _flag(monkeypatch, "*")
    resp, captured = await _list(
        [[]], newest_first_budget_ms=12000, from_email="ullenberg", near_sender=True)
    assert not _windowed_sql(captured)
    assert "total_exact" not in resp


# ── The search route ────────────────────────────────────────────────────────

async def test_the_search_route_reads_windows_when_flagged(monkeypatch) -> None:
    _flag(monkeypatch, "*")
    captured: list[tuple[str, dict]] = []

    async def fake_execute(stmt, params=None):
        sql = " ".join(str(stmt).split())
        captured.append((sql, dict(params or {})))
        r = MagicMock()
        r.scalar.return_value = 0
        r.fetchall.return_value = []
        return r

    db = AsyncMock()
    db.execute.side_effect = fake_execute
    db.begin_nested = MagicMock(side_effect=lambda: _Savepoint())
    from gateway.routes.email.transport import search

    async def call(**kw):
        args = dict(q="injector", account_id=None, folder="all", label=None, labels=None,
                    uncategorized=False, from_addr=None, to_addr=None, received_after=None,
                    received_before=None, is_read=None, is_starred=None,
                    has_attachments=None, sender_category=None, attachment_name=None,
                    importance=None, hybrid=False, light=True, page=1, page_size=3,
                    broaden=False, with_total=True,
                    user=SimpleNamespace(email="u@example.com", organization_id=ORG))
        args.update(kw)
        with patch.object(search, "_tenant_session", bind_db(db)), \
                patch.object(search, "resolve_account_filter", AsyncMock(return_value=None)):
            return await search.search_messages(**args)

    resp = await call(newest_first_budget_ms=12000)
    assert resp["total_exact"] is True and resp["total"] == 0
    assert [s for s, _ in captured if "em.received_at >= :w_lo" in s]
    assert not [s for s, _ in captured if s.startswith("SELECT COUNT(")]
    captured.clear()
    resp = await call()
    assert "total_exact" not in resp
    assert [s for s, _ in captured if s.startswith("SELECT COUNT(")]
    assert not [s for s, _ in captured if "w_lo" in s]


# ── What query_inbox says ───────────────────────────────────────────────────

_AGENT = (Path(__file__).resolve().parents[2] / "apps" / "agents"
          / "agent-email-assistant" / "agents.py")


def _agents():
    spec = importlib.util.spec_from_file_location("ea_search_windows", _AGENT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


agents = _agents()


def _email(i: int) -> dict:
    return {"id": f"id{i}", "account_id": ACCOUNT, "subject": f"s{i}",
            "received_at": "2026-12-01T10:00:00+00:00", "from_address": {"email": "a@b.io"},
            "is_read": True, "snippet": ""}


def _ask(monkeypatch, answer: dict, **kw) -> tuple[str, dict]:
    sent: dict = {}

    async def fake_get(path, params=None):
        sent.update(params or {})
        return answer

    async def labels():
        return {ACCOUNT: "me"}

    monkeypatch.setattr(agents, "_get", fake_get)
    monkeypatch.setattr(agents, "_account_labels", labels)
    return asyncio.run(agents.query_inbox(**kw)), sent


def test_query_inbox_sends_the_budget_with_a_query_only(monkeypatch) -> None:
    _, sent = _ask(monkeypatch, {"emails": [], "total": 0}, query="blades")
    assert sent["newest_first_budget_ms"] == "12000"
    _, sent = _ask(monkeypatch, {"emails": [], "total": 0}, folder="inbox")
    assert "newest_first_budget_ms" not in sent


def test_a_partial_read_names_how_far_back_it_read(monkeypatch) -> None:
    out, _ = _ask(monkeypatch, {
        "emails": [_email(1), _email(2)], "total": 2, "total_exact": False,
        "searched_back_to": "2026-03-14"}, query="blades", limit=25)
    assert "Found at least 2 emails" in out
    assert "back to 2026-03-14 only" in out
    assert "days, from_email or one folder" in out
    assert "Found 2 emails" not in out


def test_a_full_partial_page_says_that_more_mail_exists(monkeypatch) -> None:
    out, _ = _ask(monkeypatch, {
        "emails": [_email(1), _email(2)], "total": 2, "total_exact": False,
        "more_exists": True, "searched_back_to": None}, query="blades", limit=2)
    assert "Found at least 2 emails" in out
    assert "More emails exist" in out and "offset=2" in out


def test_a_full_partial_page_says_how_far_back_it_reaches(monkeypatch) -> None:
    out, _ = _ask(monkeypatch, {
        "emails": [_email(1), _email(2)], "total": 2, "total_exact": False,
        "more_exists": True, "searched_back_to": "2026-11-20"}, query="blades", limit=2)
    assert "Found at least 2 emails" in out
    assert "reach back to 2026-11-20" in out
    assert "time limit" not in out


def test_an_exact_read_keeps_its_old_words(monkeypatch) -> None:
    out, _ = _ask(monkeypatch, {
        "emails": [_email(1)], "total": 1, "total_exact": True,
        "searched_back_to": None}, query="blades")
    assert out.startswith("Found 1 emails")
    assert "at least" not in out and "time limit" not in out


def test_a_partial_read_with_no_match_is_no_zero(monkeypatch) -> None:
    out, _ = _ask(monkeypatch, {
        "emails": [], "total": 0, "total_exact": False,
        "searched_back_to": "2026-06-01"}, query="blades")
    assert "No emails matched in the mail that was read" in out
    assert "back to 2026-06-01 only" in out


def test_a_cancelled_first_window_is_the_slow_search_text(monkeypatch) -> None:
    out, _ = _ask(monkeypatch, {
        "emails": [], "total": 0, "total_exact": False,
        "searched_back_to": None}, query="blades")
    assert out == agents.SLOW_SEARCH_TEXT


def test_the_everywhere_read_says_at_least_too(monkeypatch) -> None:
    out, sent = _ask(monkeypatch, {
        "emails": [_email(1)], "total": 1, "total_exact": False,
        "searched_back_to": "2026-03-14", "broadened": False},
        query="blades", everywhere=True)
    assert sent["newest_first_budget_ms"] == "12000"
    assert "Found at least 1 emails" in out
    assert "back to 2026-03-14 only" in out



# ── Fix round 1 ─────────────────────────────────────────────────────────────

class QueryCanceled(Exception):
    """Named as the driver's class, so the cancel check finds it."""


class _FakeDb:
    """A db whose window reads give *chunks* in turn. A chunk that is an
    Exception is raised."""

    def __init__(self, chunks: list[object]) -> None:
        self.chunks = list(chunks)
        self.limits: list[int] = []

    def begin_nested(self):
        return _Savepoint()

    async def execute(self, stmt, params=None):
        sql = " ".join(str(stmt).split())
        r = MagicMock()
        r.scalar.return_value = "0"
        if sql.startswith("SELECT 'w"):
            self.limits.append((params or {})["limit"])
            item = self.chunks.pop(0) if self.chunks else []
            if isinstance(item, Exception):
                raise item
            r.fetchall.return_value = item
        return r


def _sql_for(extra: str) -> str:
    return f"SELECT 'w' WHERE {extra} LIMIT :limit OFFSET :offset"


def _rows(n: int, start_day: int = 1) -> list:
    return [_row(i, NOW - timedelta(days=start_day + i)) for i in range(n)]


async def test_a_later_page_that_the_time_limit_cut_is_not_a_no_match() -> None:
    # Page 2 of 3: offset 3. Window 1 gives 2 rows, then window 2 is cancelled.
    db = _FakeDb([_rows(2), QueryCanceled()])
    page, total, meta = await w.read_windowed(
        db, sql_for=_sql_for, params={}, offset=3, page_size=3, budget_ms=12000)
    assert page == []
    assert meta["page_unreached"] is True and meta["total_exact"] is False
    assert total == 2, "the rows that were read, never the number of the request offset"


async def test_a_page_past_the_end_of_the_whole_mailbox_is_still_a_plain_end() -> None:
    db = _FakeDb([_rows(2), [], [], []])
    page, total, meta = await w.read_windowed(
        db, sql_for=_sql_for, params={}, offset=3, page_size=3, budget_ms=12000)
    assert page == [] and total == 2
    assert meta["page_unreached"] is False and meta["total_exact"] is True


async def test_a_ranked_full_page_names_the_window_not_its_last_row() -> None:
    # Ranked order: the last row is the lowest rank. Here it is the NEWEST.
    rows = [_row(1, NOW - timedelta(days=20)), _row(2, NOW - timedelta(days=5)),
            _row(3, NOW - timedelta(days=1)), _row(4, NOW - timedelta(days=2))]
    db = _FakeDb([rows])
    _, _, meta = await w.read_windowed(
        db, sql_for=_sql_for, params={}, offset=0, page_size=3, budget_ms=12000,
        ranked=True)
    assert meta["more_exists"] is True and meta["ranked"] is True
    lower = (datetime.now(UTC) - timedelta(days=30)).date().isoformat()
    assert meta["searched_back_to"] == lower, "the lower bound of the 30 day window"
    db = _FakeDb([rows])
    _, _, meta = await w.read_windowed(
        db, sql_for=_sql_for, params={}, offset=0, page_size=3, budget_ms=12000)
    assert meta["searched_back_to"] == rows[2].received_at.date().isoformat(), (
        "a date-ordered page names its oldest row")
    assert meta["ranked"] is False


def test_an_unreached_page_says_the_time_limit_and_never_no_match(monkeypatch) -> None:
    out, _ = _ask(monkeypatch, {
        "emails": [], "total": 25, "total_exact": False, "page_unreached": True,
        "searched_back_to": "2026-03-14"}, query="blades", limit=25, offset=25)
    assert "No emails matched" not in out
    assert "time limit ended after 25 matches" in out
    assert "earlier pages" not in out
    assert "days, from_email or one folder" in out
    out, _ = _ask(monkeypatch, {
        "emails": [], "total": 25, "total_exact": False, "page_unreached": True,
        "searched_back_to": "2026-03-14"}, query="blades", everywhere=True,
        limit=25, offset=25)
    assert "No emails matched" not in out and "time limit" in out


def test_a_ranked_page_says_best_matches_since_the_date(monkeypatch) -> None:
    out, _ = _ask(monkeypatch, {
        "emails": [_email(1), _email(2)], "total": 2, "total_exact": False,
        "more_exists": True, "ranked": True, "searched_back_to": "2026-11-09",
        "broadened": False}, query="invoice", everywhere=True, limit=2)
    assert "best matches since 2026-11-09" in out
    assert "reach back" not in out and "every match" not in out


def test_a_ranked_page_after_the_first_window_says_every_match_then_the_best(monkeypatch) -> None:
    out, _ = _ask(monkeypatch, {
        "emails": [_email(1), _email(2)], "total": 2, "total_exact": False,
        "more_exists": True, "ranked": True, "searched_back_to": "2026-09-10",
        "searched_up_to": "2026-11-09", "broadened": False},
        query="invoice", everywhere=True, limit=2)
    assert ("This page shows every match since 2026-11-09, then the best matches "
            "from 2026-09-10 to 2026-11-09.") in out
    assert "best matches since" not in out


async def test_a_ranked_page_that_fills_in_window_two_names_both_bounds() -> None:
    # The reviewer's case: window 1 holds two low-rank matches, and window 2
    # holds the top-rank match. The page is the two low-rank rows plus nothing
    # of window 2 that it can claim as "the best".
    low = [_row(1, NOW - timedelta(days=2)), _row(2, NOW - timedelta(days=10))]
    top = [_row(3, NOW - timedelta(days=40))]
    db = _FakeDb([low, top])
    page, _, meta = await w.read_windowed(
        db, sql_for=_sql_for, params={}, offset=0, page_size=2, budget_ms=12000,
        ranked=True)
    assert meta["more_exists"] is True
    assert meta["searched_up_to"] is not None and meta["searched_back_to"] is not None
    assert meta["searched_up_to"] > meta["searched_back_to"]
    assert [r.subject for r in page] == ["s1", "s2"]


def test_a_full_page_with_no_more_mail_known_does_not_say_more_exists(monkeypatch) -> None:
    out, _ = _ask(monkeypatch, {
        "emails": [_email(1), _email(2)], "total": 2, "total_exact": False,
        "more_exists": False, "searched_back_to": "2026-03-14"},
        query="blades", limit=2)
    assert "More emails exist" not in out
    assert "back to 2026-03-14 only" in out
