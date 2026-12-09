"""FS-2 (Metorite task 5829), R8: a chat full-text mail read goes in windows of
received_at, newest first, on a REAL Postgres.

Production, 2026-12-09: on a mailbox of 56k mails one full-text page tested
every row, because FORCE RLS gives ``@@`` no index (it is not leakproof). A
``received_at`` comparison is leakproof, so a window of it is an index
condition of ``idx_email_messages_received_nl`` (migration 635).

The seed: one mailbox in org B. Seven mails hold the word, at 2, 10, 40, 60,
200 and 500 days old, and one with no date. Three more mails do not hold it.
That puts one match or more in each of the four windows (30, 90, 365 days,
and the rest with the undated mail). Each read runs as the NOSUPERUSER
NOBYPASSRLS app role of the promoted catalog, with org B bound.

* the order: newest first, the mail with no date last, across all windows;
* the stop: a page of 3 reads the newest 3 and says "at least";
* a later page slices the same order;
* the whole mailbox: exact total, no ``searched_back_to``;
* the budget: a clock that runs out ends the read, with a date;
* the flag off, or no budget: the old path, no ``total_exact``;
* the plan: with ``enable_seqscan`` off, a window reads
  ``idx_email_messages_received_nl`` with ``received_at`` as an Index Cond,
  and ``@@`` stays a Filter.

R7: drop the window clause and the plan test fails. Take ``NULLS LAST`` out
of the window SQL and the order test fails.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_search_windows_r8.py -v -rs
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth.roles import UserContext, UserRole
from acb_common import get_settings
from gateway.routes.email.transport import messages as messages_mod
from gateway.routes.email.transport import search as search_mod
from gateway.routes.email.transport import windows as windows_mod
from sqlalchemy import text

# Fixtures are used by name, so the import is load-bearing.
from tests.unit.test_email_keep_separate import (  # noqa: F401
    _DB_GATE,
    _LIST_OFF,
    _SEARCH_OFF,
    _account,
    _as_member,
    _assert_non_priv,
    _purge,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
OWNER = f"fs2-owner-{TAG}@fs2.test"
WORD = f"zorbl{TAG}"


def _insert(admin, *, org: str, account_id: str, subject: str,
            received_at: datetime | None) -> str:
    with admin.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, "
            "thread_id, folder, from_address, to_addresses, subject, body_text, "
            "received_at, is_read, organization_id) VALUES (CAST(:a AS uuid), "
            ":p, :t, 'inbox', CAST(:frm AS jsonb), '[]'::jsonb, :s, 'body', :r, "
            "false, CAST(:o AS uuid)) RETURNING id"),
            {"a": account_id, "p": f"pm-{uuid.uuid4().hex[:10]}",
             "t": f"t-{uuid.uuid4().hex[:8]}",
             "frm": json.dumps({"name": "N", "email": "sender@fs2.test"}),
             "s": subject, "r": received_at, "o": org}).scalar_one())


@pytest.fixture(scope="module")
def seeded(promoted):  # noqa: F811
    p = promoted
    box = _account(p.admin_engine, org=p.org_b, owner=OWNER)
    now = datetime.now(UTC)
    ids: dict[str, str] = {}
    for days in (2, 10, 40, 60, 200, 500):
        ids[f"d{days}"] = _insert(
            p.admin_engine, org=p.org_b, account_id=box,
            subject=f"{WORD} {days}", received_at=now - timedelta(days=days))
    ids["nodate"] = _insert(p.admin_engine, org=p.org_b, account_id=box,
                            subject=f"{WORD} nodate", received_at=None)
    for days in (1, 50, 300):
        _insert(p.admin_engine, org=p.org_b, account_id=box, subject="other",
                received_at=now - timedelta(days=days))
    yield {"box": box, **ids}
    _purge(p.admin_engine, OWNER)


def _me(p) -> UserContext:
    return UserContext(email=OWNER, role=UserRole.EMPLOYEE, organization_id=p.org_b)


def _order(out: dict[str, Any]) -> list[str]:
    return [str(e["id"]) for e in out["emails"]]


def _want(s: dict[str, str]) -> list[str]:
    return [s["d2"], s["d10"], s["d40"], s["d60"], s["d200"], s["d500"], s["nodate"]]


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "mail_search_windows_orgs", value, raising=False)


def _args(s: dict[str, str], **kw: Any) -> dict[str, Any]:
    return {**_LIST_OFF, "account_id": s["box"], "query": WORD, "page_size": 50, **kw}


class TestTheWindows:
    async def test_the_order_is_newest_first_and_the_undated_mail_last(
        self, promoted, app_engine, seeded, monkeypatch,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        p, s = promoted, seeded
        _flag(monkeypatch, "*")
        async with _as_member(p, p.org_b):
            got = await messages_mod.list_messages(
                user=_me(p), newest_first_budget_ms=12000, **_args(s))
        assert _order(got) == _want(s)
        assert got["emails"][-1]["received_at"] is None
        assert got["total"] == 7
        assert got["total_exact"] is True
        assert got["searched_back_to"] is None

    async def test_the_windows_give_the_same_rows_as_the_old_path(
        self, promoted, app_engine, seeded, monkeypatch,  # noqa: F811
    ):
        p, s = promoted, seeded
        _flag(monkeypatch, "")
        async with _as_member(p, p.org_b):
            old = await messages_mod.list_messages(user=_me(p), **_args(s))
        assert _order(old) == _want(s)
        assert "total_exact" not in old and "searched_back_to" not in old
        _flag(monkeypatch, "*")
        async with _as_member(p, p.org_b):
            new = await messages_mod.list_messages(
                user=_me(p), newest_first_budget_ms=12000, **_args(s))
        assert _order(new) == _order(old)

    async def test_a_full_page_stops_and_says_at_least(
        self, promoted, app_engine, seeded, monkeypatch,  # noqa: F811
    ):
        p, s = promoted, seeded
        _flag(monkeypatch, "*")
        async with _as_member(p, p.org_b):
            got = await messages_mod.list_messages(
                user=_me(p), newest_first_budget_ms=12000, **_args(s, page_size=3))
        assert _order(got) == [s["d2"], s["d10"], s["d40"]]
        assert got["total_exact"] is False
        assert got["total"] == 3, "at least the rows of the page, never a false exact count"
        # A full page says how far back it reaches: the date of its oldest row.
        assert got["searched_back_to"] == got["emails"][-1]["received_at"][:10]

    async def test_a_later_page_slices_the_same_order(
        self, promoted, app_engine, seeded, monkeypatch,  # noqa: F811
    ):
        p, s = promoted, seeded
        _flag(monkeypatch, "*")
        got_pages = []
        async with _as_member(p, p.org_b):
            for page in (1, 2, 3):
                got = await messages_mod.list_messages(
                    user=_me(p), newest_first_budget_ms=12000,
                    **_args(s, page_size=3, page=page))
                got_pages.append(got)
        assert [_order(g) for g in got_pages] == [_want(s)[0:3], _want(s)[3:6], _want(s)[6:]]
        assert [g["total_exact"] for g in got_pages] == [False, False, True]
        assert got_pages[2]["total"] == 7

    async def test_the_budget_ends_the_read_with_a_date(
        self, promoted, app_engine, seeded, monkeypatch,  # noqa: F811
    ):
        p, s = promoted, seeded
        _flag(monkeypatch, "*")
        ticks = iter(range(0, 1000, 4))
        # Each look at the clock moves it 4 s: the 12 s budget ends mid-way.
        monkeypatch.setattr(windows_mod, "_now_s", lambda: float(next(ticks)))
        async with _as_member(p, p.org_b):
            got = await messages_mod.list_messages(
                user=_me(p), newest_first_budget_ms=12000, **_args(s))
        assert got["total_exact"] is False
        assert got["searched_back_to"] is not None
        order = _order(got)
        assert order and order == _want(s)[:len(order)], "a newest-first prefix"
        assert len(order) < 7, "the budget ended the read before the whole mailbox"
        assert got["total"] == len(order)

    async def test_a_window_that_times_out_ends_the_read_and_the_session_goes_on(
        self, promoted, app_engine, seeded, monkeypatch,  # noqa: F811
    ):
        """The expected production path: a window passes its time limit. The
        database cancels it (SQLSTATE 57014), the savepoint rolls back, the
        read is partial, and the next statement of the session still runs with
        the old time limit back."""
        p, s = promoted, seeded
        monkeypatch.setattr(windows_mod, "_WINDOW_GRACE_MS", 0)

        def sql_for(extra: str) -> str:
            return ("SELECT em.id, pg_sleep(5) FROM email_messages em"
                    " WHERE em.account_id = CAST(:a AS uuid)"
                    f" AND {extra} ORDER BY em.received_at DESC NULLS LAST, em.id DESC"
                    " LIMIT :limit OFFSET :offset")

        async with _as_member(p, p.org_b), messages_mod._tenant_session() as db:
            before = (await db.execute(text("SHOW statement_timeout"))).scalar()
            rows, total, meta = await windows_mod.read_windowed(
                db, sql_for=sql_for, params={"a": s["box"]}, offset=0,
                page_size=5, budget_ms=1000)
            alive = (await db.execute(text("SELECT 1"))).scalar()
            after = (await db.execute(text("SHOW statement_timeout"))).scalar()
        assert rows == [] and total == 0
        assert meta["total_exact"] is False
        assert alive == 1, "the session must survive a cancelled window"
        assert after == before, "the time limit of the session must come back"

    async def test_another_org_reads_no_row_of_this_mailbox(
        self, promoted, app_engine, seeded, monkeypatch,  # noqa: F811
    ):
        p, s = promoted, seeded
        _flag(monkeypatch, "*")
        async with _as_member(p, p.org_a):
            got = await messages_mod.list_messages(
                user=_me(p), newest_first_budget_ms=12000, **_args(s))
        assert got["emails"] == [] and got["total"] == 0

    async def test_the_search_route_reads_the_same_order(
        self, promoted, app_engine, seeded, monkeypatch,  # noqa: F811
    ):
        p, s = promoted, seeded
        _flag(monkeypatch, "*")
        args = {**_SEARCH_OFF, "q": WORD, "account_id": s["box"], "light": True,
                "folder": "all"}
        async with _as_member(p, p.org_b):
            got = await search_mod.search_messages(
                user=_me(p), newest_first_budget_ms=12000, **args)
            small = await search_mod.search_messages(
                user=_me(p), newest_first_budget_ms=12000, **{**args, "page_size": 2})
        assert _order(got) == _want(s)
        assert got["total_exact"] is True and got["total"] == 7
        assert _order(small) == [s["d2"], s["d10"]]
        assert small["total_exact"] is False
        # A ranked page names the window that filled it, not its last row.
        assert small["ranked"] is True and small["more_exists"] is True
        # The page filled in window 2, so it also names the upper bound.
        assert small["searched_up_to"] == (
            datetime.now(UTC) - timedelta(days=30)).date().isoformat()
        assert small["searched_back_to"] == (
            datetime.now(UTC) - timedelta(days=90)).date().isoformat()  # filled in window 2


class TestThePlan:
    def test_a_window_reads_the_index_with_received_at_as_an_index_condition(
        self, promoted, app_engine, seeded,  # noqa: F811
    ):
        """The shape of a window of ``list_messages``, as the app role."""
        _assert_non_priv(app_engine)
        p, s = promoted, seeded
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                      {"o": p.org_b})
            c.execute(text("SET LOCAL enable_seqscan = off"))
            plan = "\n".join(r[0] for r in c.execute(text(
                "EXPLAIN SELECT em.id FROM email_messages em"
                " JOIN email_accounts ea ON em.account_id = ea.id"
                " WHERE em.account_id = CAST(:a AS uuid)"
                f" AND {search_mod._FTS_MATCH} @@ websearch_to_tsquery('english', :q)"
                " AND em.received_at >= :lo AND em.received_at < :hi"
                " ORDER BY em.received_at DESC NULLS LAST, em.id DESC"
                " LIMIT 50"),
                {"a": s["box"], "q": WORD,
                 "lo": datetime.now(UTC) - timedelta(days=90),
                 "hi": datetime.now(UTC) - timedelta(days=30)}))
        assert "idx_email_messages_received_nl" in plan, plan
        cond = [ln for ln in plan.splitlines() if "Index Cond" in ln]
        assert any("received_at >=" in ln and "received_at <" in ln for ln in cond), plan
        assert not any("@@" in ln for ln in cond), (
            "@@ is not leakproof, so it must stay a Filter: " + plan)
        assert "Sort" not in plan, plan
