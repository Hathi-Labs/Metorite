"""Unit tests for the inbox digest generator.

The DB session is mocked, so the SQL and bound params are inspected rather than
executed. Focus: the two honesty fixes — the "awaiting your reply" count reads
the Reply Zero status table (not an all-time inbox heuristic), and the category
filter normalises the user's selections to canonical cleanup categories.
"""
from __future__ import annotations

import contextlib
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

from gateway.routes import email as m
from gateway.routes.email.automation.identity import SELF_ADDRESSES_SQL
from gateway.routes.projects.due_day import day_start


def _is_owner_read(sql: str) -> bool:
    """The digest's read of the mailbox owner. Since EM-T8e-1 each windowed
    aggregate ALSO names ``email_accounts``, in its self subquery, so a fake
    that dispatched on ``"FROM email_accounts" in sql`` answered the
    aggregates with the owner row. Match the owner read by its start."""
    return sql.lstrip().startswith("SELECT user_id FROM email_accounts")


def _is_member_read(sql: str) -> bool:
    """``identity.resolve_self``: the rows of each mailbox of the member."""
    return sql.lstrip().startswith("SELECT o.id::text")


def _fake_db(captured: list[tuple[str, dict]]):
    async def fake_execute(stmt, params=None):
        sql = str(stmt)
        captured.append((sql, params or {}))
        r = MagicMock()
        if _is_owner_read(sql):
            r.fetchone.return_value = SimpleNamespace(user_id="me@fracktal.in")
        elif _is_member_read(sql):
            r.fetchall.return_value = [SimpleNamespace(
                id="acc-1", address="me@fracktal.in", label=None)]
        elif "COUNT(*) AS total" in sql:
            r.fetchone.return_value = SimpleNamespace(
                total=10, unread=3, inbox=8, attachments=2)
        elif "email_thread_status" in sql:
            r.scalar.return_value = 4
            r.fetchall.return_value = []
        else:
            r.fetchall.return_value = []
            r.fetchone.return_value = None
            r.scalar.return_value = 0
        return r

    db = AsyncMock()
    db.execute.side_effect = fake_execute
    return db


async def _digest(db, account_id: str, days: int, cats=None, *, full=False) -> dict:
    """The whole digest, as its three callers build it (EM-T4a-3 item 5)."""
    facts = await m.digest._digest_facts(db, account_id, days, cats, full=full)
    return await m.digest._finish_digest(account_id, facts)


async def test_needs_reply_reads_thread_status_not_inbox_heuristic() -> None:
    captured: list[tuple[str, dict]] = []
    out = await _digest(_fake_db(captured), "acc-1", 7)
    sql = " ".join(s for s, _ in captured)
    # Reads the Reply Zero status table for NEEDS_REPLY …
    assert "email_thread_status" in sql
    assert "NEEDS_REPLY" in sql
    # … and NOT the old all-time "latest message in inbox" heuristic.
    assert "WITH latest AS" not in sql
    assert out["totals"]["needs_reply"] == 4


async def test_category_filter_normalises_and_drops_non_categories() -> None:
    """The configured rule names normalise through the canonicaliser and filter
    the COMPOSED analytics aggregate's rows — since 2.7 the filter is a
    projection over the one shared computation, not a second SQL variant."""
    from unittest.mock import patch

    from gateway.routes.email.automation import analytics as an

    captured: list[tuple[str, dict]] = []
    db = _fake_db(captured)
    rows = [
        {"category": "Cold Email", "count": 3, "prev_count": 0},
        {"category": "Newsletter", "count": 5, "prev_count": 1},
        {"category": "Receipt", "count": 2, "prev_count": 0},
        {"category": "Reply", "count": 1, "prev_count": 0},
    ]
    with patch.object(an, "_categories", AsyncMock(return_value=rows)):
        out = await _digest(
            db, "acc-1", 7,
            # rule-name variants: plural alias, wrong casing/whitespace, and a
            # name that isn't a category at all.
            ["Cold Emails", " newsletter ", "My weekly roundup"],
        )
    # Only the normalised, de-junked selections survive; the thread-status row
    # ("Reply") and unselected categories are projected out.
    assert [r["category"] for r in out["by_category"]] == [
        "Cold Email", "Newsletter"]


# ── 2.7: projection + honesty ────────────────────────────────────────────────

def _fake_db_with_totals(captured: list[tuple[str, dict]]):
    """Like _fake_db but returns real inbox totals for the new aggregate query."""
    async def fake_execute(stmt, params=None):
        sql = str(stmt)
        captured.append((sql, params or {}))
        r = MagicMock()
        if _is_owner_read(sql):
            r.fetchone.return_value = SimpleNamespace(user_id="me@fracktal.in")
        elif _is_member_read(sql):
            r.fetchall.return_value = [SimpleNamespace(
                id="acc-1", address="me@fracktal.in", label=None)]
        elif "COUNT(*) AS inbox" in sql:
            r.fetchone.return_value = SimpleNamespace(
                inbox=8, unread=3, attachments=2)
        elif "email_thread_status" in sql:
            r.scalar.return_value = 4
            r.fetchall.return_value = []
        else:
            r.fetchall.return_value = []
            r.fetchone.return_value = None
            r.scalar.return_value = 0
        return r

    db = AsyncMock()
    db.execute.side_effect = fake_execute
    return db


async def test_every_aggregate_excludes_the_accounts_own_mail() -> None:
    # The digest email itself lands in the inbox from the account; counting it
    # (or self-notes / BCC-to-self) would inflate the next digest. Every windowed
    # aggregate excludes self. Since EM-T8e-1 "self" is EACH mailbox of the
    # member (D-EM-27), through the one subquery over :aid, so mail from a
    # second mailbox of the member is not new inbound mail either.
    captured: list[tuple[str, dict]] = []
    await _digest(_fake_db_with_totals(captured), "acc-1", 7)
    # The WINDOWED inbox aggregates bind :days (the digest window). The backlog-
    # aging / commitments queries read thread status + tasks, not recent inbox
    # mail, so they aren't windowed and don't carry the self-exclusion.
    windowed = [(s, p) for s, p in captured
                if "email_messages em" in s and "days" in p]
    assert windowed, "expected the windowed inbox aggregates"
    for sql, params in windowed:
        assert f"from_address->>'email') NOT IN ({SELF_ADDRESSES_SQL})" in sql, \
            sql[:200]
        assert params.get("aid") == "acc-1"
        assert ":self" not in sql, "the one-address bind is gone"


async def test_generate_digest_returns_totals_and_both_bodies() -> None:
    out = await _digest(
        _fake_db_with_totals([]), "acc-1", 1)
    # needs_reply AND awaiting: the brief reports both sides of the ledger
    # (what you owe, and what's owed to you).
    assert out["totals"] == {
        "inbox": 8, "unread": 3, "attachments": 2,
        "needs_reply": 4, "awaiting": 4}
    # Both a Markdown and an HTML body are produced for the email.
    assert "Inbox digest" in out["markdown"]
    assert out["html"].startswith("<div") and "8</b> new in inbox" in out["html"]


def test_empty_digest_is_detected() -> None:
    empty = {"totals": {"inbox": 0, "unread": 0, "attachments": 0,
                        "needs_reply": 0},
             "by_category": [], "top_senders": []}
    assert m.digest._digest_is_empty(empty) is True
    # Any new mail OR anything awaiting a reply makes it non-empty.
    assert m.digest._digest_is_empty({**empty,
        "totals": {**empty["totals"], "inbox": 1}}) is False
    assert m.digest._digest_is_empty({**empty,
        "totals": {**empty["totals"], "needs_reply": 1}}) is False


def test_digest_html_escapes_sender_and_category_text() -> None:
    html = m.digest._render_digest_html(
        "day", {"inbox": 1, "unread": 0, "attachments": 0}, 0,
        [{"category": "A & <b>", "count": 1}],
        [{"name": "<script>", "email": "x@y.com", "count": 2}])
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "A &amp; &lt;b&gt;" in html


# ── 3.11: the daily brief — backlog aging + commitments due ───────────────────


def _one_shot_db(rows: list):
    """A DB whose single execute returns `rows` from fetchall."""
    db = AsyncMock()
    db.execute.return_value = MagicMock(
        fetchall=MagicMock(return_value=rows))
    return db


def _thread_row(**over):
    base = dict(thread_id="t1", last_message_id="m1", subject="Invoice?",
                from_name="Ada", from_email="ada@x.com",
                to_name=None, to_email=None, age_days=5,
                high=False, is_read=True)
    base.update(over)
    return SimpleNamespace(**base)


def _thread_list_db(rows: list):
    """First execute returns the thread rows; the read of each mailbox of the
    member that follows (``identity.resolve_self``, EM-T8e-1) gets the one
    mailbox ``me@x.com``."""
    async def fake_execute(stmt, params=None):
        if _is_member_read(str(stmt)):
            return MagicMock(fetchall=MagicMock(return_value=[SimpleNamespace(
                id="acc-1", address="me@x.com", label=None)]))
        return MagicMock(fetchall=MagicMock(return_value=rows))

    db = AsyncMock()
    db.execute.side_effect = fake_execute
    return db


async def test_backlog_aging_reads_needs_reply_oldest_first() -> None:
    db = _thread_list_db([_thread_row()])
    out = await m.digest._digest_backlog_aging(db, "acc-1")
    sql = str(db.execute.call_args_list[0][0][0])
    assert "status = 'NEEDS_REPLY'" in sql
    assert "ORDER BY ts.last_message_at ASC" in sql   # oldest first (the brief)
    # Rows carry identity for the dashboard: the thread AND its last message,
    # plus WHO the loop is with (sender, since the last message is theirs), and
    # the priority signals the dashboard badges.
    assert out == [{"subject": "Invoice?", "age_days": 5, "thread_id": "t1",
                    "message_id": "m1", "who": "Ada",
                    "important": False, "unread": False}]


def _brief_flag_db(on: bool | None) -> AsyncMock:
    db = AsyncMock()
    db.execute.return_value = MagicMock(fetchone=MagicMock(
        return_value=None if on is None
        else SimpleNamespace(morning_brief_enabled=on)))
    return db


def _facts(**over) -> dict:
    return {
        "period_days": 1,
        "totals": {"inbox": 0, "unread": 0, "attachments": 0, "needs_reply": 1},
        "by_category": [], "top_senders": [], "awaiting": [], "commitments": [],
        "backlog": [{"subject": "Invoice?", "who": "Ada", "age_days": 3}],
        "brief_on": True, **over}


async def test_morning_brief_is_off_by_default_no_llm_call() -> None:
    # The opt-in one-liner must cost nothing unless enabled: with the flag off
    # (or unset), the digest has no brief and never calls the model.
    llm = AsyncMock(return_value=({"brief": "x"}, "", {}))
    for on in (False, None):
        assert await m.digest._morning_brief_on(_brief_flag_db(on), "acc-1") is False
    with patch.object(m.digest, "_llm_json", llm):
        out = await m.digest._finish_digest("acc-1", _facts(brief_on=False))
    assert out["brief"] == ""
    llm.assert_not_awaited()


async def test_a_failed_read_of_the_brief_switch_is_off() -> None:
    """It ends no transaction: a rollback here would end the tenant too."""
    db = AsyncMock()
    db.execute.side_effect = RuntimeError("column does not exist")
    assert await m.digest._morning_brief_on(db, "acc-1") is False
    db.rollback.assert_not_awaited()


async def test_morning_brief_generates_when_enabled() -> None:
    async def fake_llm(*a, **k):
        return {"brief": "2 urgent: Ada's invoice, the contract."}, "", {}

    assert await m.digest._morning_brief_on(_brief_flag_db(True), "acc-1") is True
    with patch.object(m.digest, "_llm_json", fake_llm):
        out = await m.digest._finish_digest("acc-1", _facts())
    assert "urgent" in out["brief"]
    assert "urgent" in out["markdown"] and "urgent" in out["html"]
    # The switch of the brief is no part of the answer: ten keys, as before.
    assert set(out) == {
        "period_days", "totals", "by_category", "top_senders", "backlog",
        "awaiting", "commitments", "brief", "markdown", "html"}


async def test_dashboard_backlog_ranks_by_priority_not_age() -> None:
    # The live dashboard (prioritized=True) orders the reply queue by an urgency
    # score — importance + unread + capped age — so an important unread thread
    # from today outranks an ancient dead loop. The emailed brief stays
    # oldest-first (asserted above).
    db = _thread_list_db([_thread_row(high=True, is_read=False)])
    out = await m.digest._digest_backlog_aging(db, "acc-1", prioritized=True)
    sql = str(db.execute.call_args_list[0][0][0])
    assert "importance" in sql.lower() and "DESC" in sql
    assert "ORDER BY ts.last_message_at ASC" not in sql  # not the plain-age order
    assert out[0]["important"] is True and out[0]["unread"] is True


async def test_thread_lists_ignore_trashed_threads() -> None:
    """A thread whose last message the user trashed/junked is not an open loop.
    Live: a trashed sick-leave thread sat in "awaiting your reply" for weeks."""
    db = _thread_list_db([])
    await m.digest._digest_backlog_aging(db, "acc-1")
    sql = str(db.execute.call_args_list[0][0][0])
    assert "'trash'" in sql and "'junk'" in sql
    # …and so does the count the stat row shows.
    db2 = AsyncMock()
    db2.execute.return_value = MagicMock(scalar=MagicMock(return_value=0))
    await m.digest._digest_needs_reply(db2, "acc-1")
    assert "'trash'" in str(db2.execute.call_args[0][0])


async def test_thread_lists_ignore_snoozed_threads() -> None:
    """A currently-snoozed conversation is not a live open loop: the inbox hides
    it, and the dashboard's Snooze action must actually remove the row — before
    this, the optimistic drop was undone by the quiet re-sync and the thread
    (and its count) came straight back. It reappears once snoozed_until passes."""
    db = _thread_list_db([])
    await m.digest._digest_backlog_aging(db, "acc-1")
    sql = str(db.execute.call_args_list[0][0][0])
    assert "snoozed_until > now()" in sql
    # The stat-row counts share the same predicate.
    db2 = AsyncMock()
    db2.execute.return_value = MagicMock(scalar=MagicMock(return_value=0))
    await m.digest._digest_needs_reply(db2, "acc-1")
    assert "snoozed_until > now()" in str(db2.execute.call_args[0][0])


async def test_awaiting_reads_the_other_side_of_the_ledger() -> None:
    """"Waiting on them" = AWAITING threads; when the last message is the
    user's own, the counterparty shown is its recipient."""
    db = _thread_list_db([_thread_row(
        from_name=None, from_email="me@x.com", to_name="Bob",
        to_email="bob@y.com")])
    out = await m.digest._digest_awaiting(db, "acc-1")
    sql = str(db.execute.call_args_list[0][0][0])
    assert "status = 'AWAITING'" in sql
    assert out[0]["who"] == "Bob"


async def test_commitments_are_best_effort_when_tasks_absent() -> None:
    # The tasks feature may be absent in a deploy; a digest must never fail
    # on it.
    db = AsyncMock()
    db.execute.side_effect = RuntimeError("relation pm_tasks does not exist")
    assert await m.digest._digest_commitments(db, "acc-1") == []
    # …and best-effort means the SESSION survives: a failed query aborts the
    # transaction, so without a rollback every later query in the request dies
    # with InFailedSQLTransaction (how /digest/send 500'd in prod while the
    # preview looked fine — the preview simply had no queries after this one).
    db.rollback.assert_awaited_once()


class _Seam:
    """The one task seam (WS-39 S8c), answering `items_by_origin`."""

    name = "recording"

    def __init__(self, items):
        self.items = items
        self.calls = []

    async def items_by_origin(self, db, uid, key, value, **kw):
        self.calls.append((uid, key, value, kw))
        return list(self.items)


def _seam(monkeypatch, items):
    from gateway.routes.tasks import item_source as seam

    src = _Seam(items)
    monkeypatch.setattr(seam, "item_source", lambda: src)
    return src


def _commitments_db(latest=()):
    """The owner lookup, then the latest-message lookup per thread."""
    calls = []

    async def execute(stmt, params=None):
        sql = str(stmt)
        calls.append((sql, params or {}))
        r = MagicMock()
        if "FROM email_accounts" in sql:
            r.fetchone.return_value = SimpleNamespace(user_id="me@fracktal.in")
        else:
            r.fetchall.return_value = [
                SimpleNamespace(thread_id=t, message_id=mid)
                for t, mid in latest]
        return r

    db = AsyncMock()
    db.execute.side_effect = execute
    db.calls = calls
    return db


def _task(tid, title, due=None, thread=None):
    origin = {"kind": "email", "account_id": "acc-1"}
    if thread:
        origin["thread_id"] = thread
    return SimpleNamespace(id=tid, title=title, due_at=due, origin=origin)


async def test_commitments_read_the_one_seam_for_the_accounts_owner(
    monkeypatch,
) -> None:
    """WS-39 S8c: the tasks are the account OWNER'S, keyed on
    `origin.account_id`, and read through `item_source()`. Which tasks are
    open is the seam's rule, not a query here."""
    now = datetime.now(UTC)
    overdue = now - timedelta(days=2)
    src = _seam(monkeypatch, [
        _task("task-1", "Send quote", due=overdue, thread="t9"),
        _task("task-2", "Far away", due=now + timedelta(days=30)),
        _task("task-3", "Call back"),
    ])
    db = _commitments_db(latest=[("t9", "m9")])
    out = await m.digest._digest_commitments(db, "acc-1")
    assert src.calls == [("me@fracktal.in", "account_id", "acc-1", {})]
    # Horizon 3 days: the far task and the undated one are left out.
    assert out == [{"title": "Send quote", "due": overdue.strftime("%b %d"),
                    "overdue": True, "task_id": "task-1", "thread_id": "t9",
                    "message_id": "m9"}]
    # message_id (the latest message of the linked thread) lets the dashboard
    # open the email the commitment came from. One query for all threads.
    (sql, params), = [c for c in db.calls if "email_messages" in c[0]]
    assert "DISTINCT ON (em.thread_id)" in sql
    assert params == {"aid": "acc-1", "tids": ["t9"]}
    assert not any("gtd_" in c[0] for c in db.calls)


def _zoned_db(zone: str):
    """``_commitments_db`` that also answers the read of the owner's zone."""
    db = _commitments_db()
    plain = db.execute.side_effect

    async def execute(stmt, params=None):
        got = await plain(stmt, params)
        if "SELECT timezone FROM user_settings" in str(stmt):
            got.fetchone.return_value = SimpleNamespace(timezone=zone)
        return got

    db.execute.side_effect = execute
    return db


class TestTheOneRuleOfLateWork:
    """RX-5. A commitment is a ``pm_tasks`` row, so the digest reads it as My
    Day reads it. Mutation: put back ``due < at`` and these fail."""

    #: 08:00 in Kolkata on 6 November.
    NOW = datetime(2026, 11, 6, 2, 30, tzinfo=UTC)
    #: A task of 6 November that a chat stored at midnight UTC.
    STORED = datetime(2026, 11, 6, 0, 0, tzinfo=UTC)

    def test_the_task_of_the_reviewer_reads_due_today(self) -> None:
        assert m.digest._overdue(self.STORED, "Asia/Kolkata", self.NOW) is False
        assert m.digest._due_day(self.STORED, "Asia/Kolkata").isoformat() == "2026-11-06"

    def test_a_row_with_no_date_is_never_late(self) -> None:
        assert m.digest._overdue(None, "Asia/Kolkata", self.NOW) is False

    @staticmethod
    def _start_of_today(zone: str) -> datetime:
        return day_start(zone, datetime.now(UTC)).astimezone(UTC)

    async def test_the_first_second_of_today_is_not_overdue(self, monkeypatch) -> None:
        """The old rule called this late for all of today."""
        due = self._start_of_today("Asia/Kolkata")
        _seam(monkeypatch, [_task("task-1", "Send quote", due=due)])
        out = await m.digest._digest_commitments(_zoned_db("Asia/Kolkata"), "acc-1")
        assert out[0]["overdue"] is False

    async def test_the_last_second_of_yesterday_is_overdue(self, monkeypatch) -> None:
        due = self._start_of_today("Asia/Kolkata") - timedelta(seconds=1)
        _seam(monkeypatch, [_task("task-1", "Send quote", due=due)])
        out = await m.digest._digest_commitments(_zoned_db("Asia/Kolkata"), "acc-1")
        assert out[0]["overdue"] is True

    async def test_the_date_is_the_date_of_the_owner(self, monkeypatch) -> None:
        """Midnight in Auckland is the day before in UTC."""
        due = self._start_of_today("Pacific/Auckland")
        _seam(monkeypatch, [_task("task-1", "Send quote", due=due)])
        out = await m.digest._digest_commitments(_zoned_db("Pacific/Auckland"), "acc-1")
        local = due.astimezone(ZoneInfo("Pacific/Auckland"))
        assert out[0]["due"] == local.strftime("%b %d") != due.strftime("%b %d")

    async def test_a_promise_uses_the_same_rule(self, monkeypatch) -> None:
        _seam(monkeypatch, [_task("task-1", "Send quote", due=self.STORED)])

        async def owner(*_a, **_k):
            return None

        @contextlib.asynccontextmanager
        async def session():
            yield _zoned_db("Asia/Kolkata")

        monkeypatch.setattr(m.digest, "_assert_account_owner", owner)
        monkeypatch.setattr(m.digest, "_tenant_session", session)
        got = await m.digest.promise_tasks(
            SimpleNamespace(email="me@fracktal.in"), "acc-1", horizon_days=3, limit=8,
            now=self.NOW)
        assert got[0]["overdue"] is False

    async def test_a_commitment_with_no_date_reads_no_zone(self, monkeypatch) -> None:
        _seam(monkeypatch, [_task("task-1", "Call back")])
        db = _commitments_db()
        await m.digest._digest_commitments(db, "acc-1", include_undated=True)
        assert not [c for c in db.calls if "user_settings" in c[0]]


async def test_dashboard_mode_includes_undated_commitments(monkeypatch) -> None:
    """3 of the 4 live commitments had no due date and were invisible to the
    horizon filter. The dashboard (full) projection includes them; the emailed
    brief keeps the due-soon horizon."""
    soon = datetime.now(UTC) + timedelta(days=1)
    _seam(monkeypatch, [_task("task-2", "Call back"),
                        _task("task-1", "Soon", due=soon)])
    db = _commitments_db()
    out = await m.digest._digest_commitments(
        db, "acc-1", include_undated=True)
    # Dated first, undated last: the order the SQL gave with NULLS LAST.
    assert [c["task_id"] for c in out] == ["task-1", "task-2"]
    assert out[1]["due"] is None and out[1]["overdue"] is False
    # No linked thread → message_id null, row not openable, and no lookup.
    assert out[1]["message_id"] is None
    assert not [c for c in db.calls if "email_messages" in c[0]]
    # …and the renderers say "no due date" instead of crashing on None.
    assert "no due date" in m.digest._due_phrase(out[1])


async def test_commitments_limit_applies_after_the_order(monkeypatch) -> None:
    now = datetime.now(UTC)
    _seam(monkeypatch, [
        _task(f"task-{i}", f"T{i}", due=now + timedelta(hours=10 - i))
        for i in range(5)])
    out = await m.digest._digest_commitments(
        _commitments_db(), "acc-1", limit=2)
    assert [c["task_id"] for c in out] == ["task-4", "task-3"]


async def test_commitments_for_an_unknown_account_are_empty(
    monkeypatch,
) -> None:
    src = _seam(monkeypatch, [_task("task-1", "x")])
    db = AsyncMock()
    db.execute.return_value = MagicMock(fetchone=MagicMock(return_value=None))
    assert await m.digest._digest_commitments(db, "acc-x") == []
    assert not src.calls


def test_a_quiet_inbox_with_commitments_still_sends() -> None:
    # The point of a daily brief: even a day with no new mail is worth sending if
    # I owe something. Commitments (or an aging backlog) keep it non-empty.
    base = {"totals": {"inbox": 0, "unread": 0, "attachments": 0,
                       "needs_reply": 0},
            "by_category": [], "top_senders": [], "backlog": []}
    assert m.digest._digest_is_empty(base) is True
    assert m.digest._digest_is_empty(
        {**base, "commitments": [{"title": "x", "due": "Jul 25",
                                  "overdue": False}]}) is False
    assert m.digest._digest_is_empty(
        {**base, "backlog": [{"subject": "y", "age_days": 3}]}) is False


def test_brief_sections_render_in_both_bodies() -> None:
    backlog = [{"subject": "Contract review", "age_days": 4}]
    commitments = [{"title": "Send the deck", "due": "Jul 25", "overdue": True}]
    md = m.digest._render_digest_markdown(
        "day", {"inbox": 1, "unread": 0, "attachments": 0}, 2,
        [], [], backlog, commitments)
    assert "Commitments due" in md and "Send the deck" in md
    assert "Awaiting your reply" in md and "Contract review" in md
    html = m.digest._render_digest_html(
        "day", {"inbox": 1, "unread": 0, "attachments": 0}, 2,
        [], [], backlog, commitments)
    assert "Commitments due" in html and "overdue" in html
    assert "Contract review" in html


# ── WS-58 MD-3d: the digest did not change (my_day_feed.md §5.9 item 12) ─────
#
# MD-3d gave `_digest_thread_list` its optional bounds and moved the body of
# `_digest_commitments` into a core that raises. The live digest must send
# the same statements and give the same output. The base code is kept word
# for word in `_digest_before_md3d.py`. The R8 half is
# `test_feed_mail_kinds_r8.py::TestTheDigestOnARealDatabase`.


def _recording_db(captured: list[tuple[str, dict]]):
    """One fake for every read of `_digest_facts`, recording each
    statement and its parameters as the database would get them."""
    now = datetime.now(UTC)

    async def execute(stmt, params=None):
        sql = str(stmt)
        captured.append((sql, dict(params or {})))
        r = MagicMock()
        if _is_owner_read(sql):
            r.fetchone.return_value = SimpleNamespace(user_id="me@fracktal.in")
        elif _is_member_read(sql):
            r.fetchall.return_value = [SimpleNamespace(
                id="acc-1", address="me@fracktal.in", label=None)]
        elif "COUNT(*) AS inbox" in sql:
            r.fetchone.return_value = SimpleNamespace(inbox=8, unread=3, attachments=2)
        elif "SELECT COUNT(*) FROM email_thread_status" in sql:
            r.scalar.return_value = 2
        elif "FROM email_thread_status ts" in sql:
            r.fetchall.return_value = [
                _thread_row(thread_id="t1", last_message_id="m1", last_at=now,
                            from_email="me@fracktal.in", to_email="dana@x.com"),
                _thread_row(thread_id="t2", last_message_id=None, last_at=None)]
        elif "DISTINCT ON (em.thread_id)" in sql:
            r.fetchall.return_value = [SimpleNamespace(thread_id="t9", message_id="m9")]
        else:
            r.fetchall.return_value = []
            r.fetchone.return_value = None
            r.scalar.return_value = 0
        return r

    db = AsyncMock()
    db.execute.side_effect = execute
    return db


class TestTheDigestDidNotChange:
    """Done-when 8 of MD-3d: with no bound, the digest does not change."""

    @staticmethod
    async def _run(monkeypatch, *, old: bool) -> tuple[list, list]:
        from tests.unit import _digest_before_md3d as before

        now = datetime.now(UTC)
        _seam(monkeypatch, [
            _task("task-1", "Send quote", due=now - timedelta(days=2), thread="t9"),
            _task("task-2", "Far away", due=now + timedelta(days=30)),
            _task("task-3", "Call back"),
            _task("task-4", "Ship it", due=now + timedelta(days=1)),
        ])
        if old:
            monkeypatch.setattr(m.digest, "_digest_thread_list",
                                before.old_digest_thread_list)
            monkeypatch.setattr(m.digest, "_digest_commitments",
                                before.old_digest_commitments)
        captured: list[tuple[str, dict]] = []
        outputs = []
        for days, full in ((1, False), (7, False), (1, True)):
            outputs.append(await _digest(
                _recording_db(captured), "acc-1", days, ["Cold Emails"], full=full))
        monkeypatch.undo()
        return captured, outputs

    async def test_each_statement_and_parameter_is_the_old_one(self, monkeypatch) -> None:
        old_sql, _ = await self._run(monkeypatch, old=True)
        new_sql, _ = await self._run(monkeypatch, old=False)
        # RX-5 adds one read on purpose: the owner's zone, for the one rule of
        # late work. Each digest with a dated row reads it once.
        zone = [c for c in new_sql if "SELECT timezone FROM user_settings" in c[0]]
        assert len(zone) == 3
        new_sql = [c for c in new_sql if "SELECT timezone FROM user_settings" not in c[0]]
        assert len(new_sql) == len(old_sql) > 20
        for (sql_new, p_new), (sql_old, p_old) in zip(new_sql, old_sql, strict=True):
            assert sql_new == sql_old
            assert p_new == p_old

    async def test_the_output_is_the_old_one(self, monkeypatch) -> None:
        _, old_out = await self._run(monkeypatch, old=True)
        _, new_out = await self._run(monkeypatch, old=False)
        assert new_out == old_out
        # Non-vacuity: each list the change touched holds rows.
        assert all(out["backlog"] and out["awaiting"] for out in new_out)
        assert [c["task_id"] for c in new_out[0]["commitments"]] == ["task-1", "task-4"]
        assert new_out[2]["commitments"][-1]["task_id"] == "task-3"  # undated, full

    async def test_a_failed_read_still_gives_an_empty_list(self) -> None:
        """The wrapper keeps the digest best-effort, and its session usable."""
        db = AsyncMock()
        db.execute.side_effect = RuntimeError("relation pm_tasks does not exist")
        assert await m.digest._digest_commitments(db, "acc-1") == []
        db.rollback.assert_awaited_once()

    async def test_the_digest_still_reads_every_captured_task(self, monkeypatch) -> None:
        """The digest passes no `commitment` flag (§5.9 rule 10.1 is the
        feed's rule, never the digest's)."""
        src = _seam(monkeypatch, [])
        await m.digest._digest_commitments(_commitments_db(), "acc-1")
        assert src.calls == [("me@fracktal.in", "account_id", "acc-1", {})]


# ── APR-3: the approval read is dark (email_app_master_plan.md §26.7) ────────
#
# APR-3 gave `needs_reply_threads` a read of the approval mark, behind
# EMAIL_APPROVAL_ASK_ORGS. With the flag off it must send the statement of
# before and give the rows of before, even when each row holds a mark. The
# base code is kept word for word in `_feed_before_apr3.py`. The R8 half is
# `test_email_approval_ask_r8.py`.


#: The time of the last message of each thread row, the same in each run.
_APR3_AT = datetime(2026, 12, 21, 9, 30, tzinfo=UTC)


def _marked_db(captured: list[tuple[str, dict]]):
    """The recording fake of the digest, and each thread row holds a mark,
    as a stored row with ``approval_ask = true`` would."""
    inner = _recording_db(captured)
    read = inner.execute.side_effect

    async def execute(stmt, params=None):
        r = await read(stmt, params)
        if "FROM email_thread_status ts" in str(stmt):
            rows = r.fetchall.return_value
            for row in rows:
                row.approval_ask = True
                if row.last_at is not None:
                    row.last_at = _APR3_AT  # one instant for both runs
        return r

    inner.execute.side_effect = execute
    return inner


class TestTheApprovalReadIsDark:
    """§26.7 APR-3 item 4, at the read: the flag off is main, byte for byte."""

    @staticmethod
    async def _run(monkeypatch, *, old: bool, flag: str) -> tuple[list, list]:
        from acb_common import get_settings
        from acb_common.db import bind_tenant, release_tenant

        from tests.unit import _feed_before_apr3 as before

        captured: list[tuple[str, dict]] = []
        owner: list[tuple] = []

        @contextlib.asynccontextmanager
        async def session():
            yield _marked_db(captured)

        async def assert_owner(db, account_id, user_email, **kw):
            owner.append((account_id, user_email, kw))

        monkeypatch.setattr(m.digest, "_tenant_session", session)
        monkeypatch.setattr(m.digest, "_assert_account_owner", assert_owner)
        monkeypatch.setattr(get_settings(), "email_approval_ask_orgs", flag)
        read = before.old_needs_reply_threads if old else m.digest.needs_reply_threads
        user = SimpleNamespace(email="me@fracktal.in")
        token = bind_tenant("00000000-0000-0000-0000-0000000000a3")
        try:
            out = await read(user, "acc-1", 15)
        finally:
            release_tenant(token)
        monkeypatch.undo()
        return [*captured, ("owner", {"calls": owner})], out

    async def test_with_the_flag_off_the_read_is_mains(self, monkeypatch) -> None:
        old_sql, old_out = await self._run(monkeypatch, old=True, flag="")
        new_sql, new_out = await self._run(monkeypatch, old=False, flag="")
        assert new_sql == old_sql
        assert new_out == old_out
        assert json.dumps(new_out, default=str) == json.dumps(old_out, default=str)
        # Non-vacuity: the thread read ran, and its rows held a mark.
        assert any("FROM email_thread_status ts" in s for s, _ in new_sql)
        assert [t["thread_id"] for t in new_out] == ["t1", "t2"]
        assert not any("approval_ask" in s for s, _ in new_sql)

    async def test_the_control_the_flag_on_changes_the_read(self, monkeypatch) -> None:
        """The compare above sees a change: the same run with the flag on
        differs in its statement and in its rows."""
        from gateway.routes.email.digest import _APPROVAL_MARK

        old_sql, old_out = await self._run(monkeypatch, old=True, flag="")
        new_sql, new_out = await self._run(monkeypatch, old=False, flag="*")
        assert new_sql != old_sql
        assert new_out != old_out
        thread = next(s for s, _ in new_sql if "FROM email_thread_status ts" in s)
        assert f"ORDER BY {_APPROVAL_MARK} DESC, ts.last_message_at ASC" in thread
        assert [t["approval_ask"] for t in new_out] == [True, True]
