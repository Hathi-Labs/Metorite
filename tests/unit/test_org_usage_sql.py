"""ORG-USAGE-1, the hermetic half: the read SQL selects no content (§12.5).

Spec: ``project-docs/specs/launch_surface.md`` §12.5 rule 1 and §12.8, slice
ORG-USAGE-1, item (e). D273. Metorite task 6259. The R8 half is
``test_org_usage_r8.py``.

⚠️ **Hermetic on purpose.** This rule must never skip: it is the rule that a
well-meaning agent breaks by adding one useful column, such as a chat title.

⚠️ **The check reads the AST, never the raw file text**, in the shape of
``test_customer_console_spend_reads.py::TestNoModelReachesTheCustomer``. A
docstring that says "never select ``content``" must not satisfy a check of
the SQL, so the extractor takes the string literals of the module and drops
each docstring.

It also pins three facts that the R8 half cannot see:

* The day of the report is the Console's day: ``REPORT_TZ`` equals
  ``store.RANGE_TZ``, and the word for credits with no member equals
  ``store.UNATTRIBUTED_ACTIVITY``.
* The route declares the flag, the admin floor and ``admin:audit:read``, and
  the capability is in the closed list (§12.4: no new grant word).
* The Console client sends the window to the per-member door only, so the
  Billing page's ``/billing/usage/members`` sends none.
"""

from __future__ import annotations

import ast
import asyncio
import pathlib
import re
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
USAGE = _ROOT / "apps/services/gateway/gateway/routes/admin/usage.py"
ME = _ROOT / "apps/services/gateway/gateway/routes/admin/me.py"
STORE = _ROOT / "apps/services/customer_console/customer_console/store.py"

#: The columns that §12.5 rule 1 names. The text of a message, of its
#: reasoning and of its tool events, a title, a description or a body of any
#: table, and the model or the tier of a usage row (D66).
FORBIDDEN = (
    "content", "reasoning", "tool_events", "custom_events", "agent_state",
    "progress_lines", "title", "description", "body", "model", "tier",
)


def _docstring_nodes(tree: ast.Module) -> set[int]:
    """The ids of each docstring node of the module, a class or a function."""
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                out.add(id(body[0].value))
    return out


def _sql_literals(tree: ast.Module) -> str:
    """Every string literal of the module EXCEPT the docstrings."""
    skip = _docstring_nodes(tree)
    return " ".join(
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        and id(node) not in skip
    )


def _constants(tree: ast.Module) -> dict[str, Any]:
    """The module-level ``NAME = <literal>`` assignments."""
    out: dict[str, Any] = {}
    for node in tree.body:
        targets: list[ast.expr] = []
        value: ast.expr | None = None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        for target in targets:
            if isinstance(target, ast.Name) and isinstance(value, ast.Constant):
                out[target.id] = value.value
    return out


@pytest.fixture(scope="module")
def usage_tree() -> ast.Module:
    return ast.parse(USAGE.read_text(encoding="utf-8"))


class TestNoContentInTheRead:
    @pytest.mark.parametrize("column", FORBIDDEN)
    def test_the_read_sql_selects_no_content(self, usage_tree, column) -> None:
        """🔴 §12.5 rule 1 and D273 point 2: counts only, never content."""
        sql = _sql_literals(usage_tree)
        assert not re.search(rf"\b{column}\b", sql, re.IGNORECASE), (
            f"routes/admin/usage.py names {column!r} in a string literal. The "
            "usage report counts; it never reads the text of a message, a task "
            "or a tool run, and never a model or a tier (§12.5, D66)."
        )

    def test_the_read_statements_are_the_sql_the_fence_reads(self, usage_tree) -> None:
        """Non-vacuity. The four statements of the read are module constants,
        so the extractor above reads each one. The build count is the owner
        module's (``TestTheBuildCount``)."""
        consts = _constants(usage_tree)
        names = ("ROSTER_SQL", "QUESTIONS_SQL", "TASKS_SQL", "LAST_ACTIVE_SQL")
        sql = _sql_literals(usage_tree)
        for name in names:
            assert name in consts, f"{name} is gone from usage.py"
            assert consts[name] in sql
        assert "chat_message" in sql and "pm_tasks" in sql

    def test_the_extractor_reads_sql_and_ignores_prose(self) -> None:
        """The fence of the fence: it must fail on a real column, and pass on
        prose about one."""
        clean = ast.parse(
            '"""This module never selects content or a title."""\n'
            'Q = "SELECT COUNT(*) FROM chat_message"\n'
        )
        dirty = ast.parse(
            '"""Innocent prose."""\n'
            'Q = "SELECT m.content FROM chat_message m"\n'
        )
        assert not re.search(r"\bcontent\b", _sql_literals(clean))
        assert re.search(r"\bcontent\b", _sql_literals(dirty))

    def test_each_window_statement_carries_the_org_and_the_window(self, usage_tree) -> None:
        consts = _constants(usage_tree)
        for name in ("QUESTIONS_SQL", "TASKS_SQL"):
            sql = consts[name]
            assert "organization_id = CAST(:org AS uuid)" in sql, name
            assert ">= :lo" in sql and "< :hi" in sql, name
        # Fix round 1: the last-active read is bounded by the org and 90 days
        # in each of its halves (§12.3). ORG-USAGE-3b adds the third half, the
        # visit stamp, with the same two bounds.
        last = consts["LAST_ACTIVE_SQL"]
        assert last.count("organization_id = CAST(:org AS uuid)") == 3
        assert last.count("created_at >= :since") == 2
        assert last.count("u.last_active_at >= :since") == 1
        assert consts["LAST_ACTIVE_DAYS"] == 90
        assert consts["ROSTER_SQL"].count("organization_id = CAST(:org AS uuid)") == 1

    def test_each_email_key_is_lower_cased(self, usage_tree) -> None:
        """§12.8 item (m): the join on email ignores case."""
        consts = _constants(usage_tree)
        for name in ("QUESTIONS_SQL", "TASKS_SQL", "LAST_ACTIVE_SQL", "ROSTER_SQL"):
            assert "lower(" in consts[name], name
            for column in ("author_email", "created_by", "member_email"):
                for hit in re.finditer(rf"GROUP BY ([^\n]*\b{column}\b[^\n]*)", consts[name]):
                    assert "lower(" in hit.group(1), (name, hit.group(0))


    def test_a_recurring_copy_is_left_out_of_both_task_reads(self, usage_tree) -> None:
        """Task 6272: both task reads leave a copy out by its durable mark. They
        also leave out a task that is newer than its live rule, for a copy
        that the old gateway made with no mark."""
        consts = _constants(usage_tree)
        for name in ("TASKS_SQL", "LAST_ACTIVE_SQL"):
            sql = consts[name]
            assert sql.count("t.recurrence_copy IS NOT TRUE") == 1, name
            assert "r.id = t.recurrence_id" in sql, name
            assert "r.organization_id = t.organization_id" in sql, name
            assert "t.created_at > r.created_at" in sql, name


class TestTheBuildCount:
    """Fix round 2: the build count lives in the one owner of ``user_tool_runs``."""

    def test_the_owner_reads_a_count_in_the_window_of_the_bound_org(self) -> None:
        pytest.importorskip("gateway.studio.user_tool_runs", reason="gateway not installed")
        from gateway.studio import user_tool_runs as owner

        sql = owner._BUILDS_BY_MEMBER_SQL
        for column in FORBIDDEN:
            assert not re.search(rf"\b{column}\b", sql, re.IGNORECASE), column
        assert "COUNT(*)" in sql and "phase = 'build'" in sql
        assert "started_at >= :lo" in sql and "started_at < :hi" in sql
        assert "GROUP BY lower(member_email)" in sql
        assert "current_setting('app.tenant_id', true)" in sql

    def test_the_report_calls_the_owner(self) -> None:
        src = USAGE.read_text(encoding="utf-8")
        assert "from gateway.studio.user_tool_runs import builds_by_member" in src
        assert "await builds_by_member(db, lo, hi)" in src
        assert not re.search(r"(?i)\b(?:from|join)\s+user_tool_runs\b", src)


class TestOneDayOneWord:
    def test_the_day_is_the_consoles_day(self, usage_tree) -> None:
        store = _constants(ast.parse(STORE.read_text(encoding="utf-8")))
        mine = _constants(usage_tree)
        assert mine["REPORT_TZ"] == store["RANGE_TZ"] == "Asia/Kolkata"
        assert mine["_UNATTRIBUTED"] == store["UNATTRIBUTED_ACTIVITY"]
        assert mine["USAGE_WINDOW_DAYS"] == 7

    def test_the_window_is_seven_india_days_today_included(self) -> None:
        from datetime import datetime
        from zoneinfo import ZoneInfo

        pytest.importorskip("gateway.routes.admin", reason="gateway not installed")
        from gateway.routes.admin.usage import report_window

        # 20:00 UTC on 13 December is 01:30 on 14 December in India.
        start, end, lo, hi = report_window(datetime(2026, 12, 13, 20, 0, tzinfo=ZoneInfo("UTC")))
        assert (start, end) == (date(2026, 12, 8), date(2026, 12, 14))
        assert lo.isoformat() == "2026-12-08T00:00:00+05:30"
        assert hi.isoformat() == "2026-12-15T00:00:00+05:30"

    def test_last_active_reads_90_india_days_today_included(self) -> None:
        from datetime import datetime
        from zoneinfo import ZoneInfo

        pytest.importorskip("gateway.routes.admin", reason="gateway not installed")
        from gateway.routes.admin.usage import last_active_since

        since = last_active_since(datetime(2026, 12, 13, 20, 0, tzinfo=ZoneInfo("UTC")))
        # 14 December in India, less 89 days, at midnight in India.
        assert since.isoformat() == "2026-09-16T00:00:00+05:30"


class TestTheGate:
    def test_the_route_declares_the_flag_the_floor_and_the_audit_read(self, usage_tree) -> None:
        """Both routes (the report and its status check) carry the same gates."""
        src = USAGE.read_text(encoding="utf-8")
        # Five routes carry the flag: the report, its CSV (ORG-USAGE-2c), its
        # check, the own read and its check (ORG-USAGE-3a). Only the three
        # admin routes carry the admin gates.
        assert src.count("Depends(require_member_usage_flag)") == 5
        assert src.count("require_permission(AUDIT_READ)") == 3
        assert src.count("Depends(require_admin_user)") == 3
        assert _constants(usage_tree)["AUDIT_READ"] == "admin:audit:read"

    def test_the_own_read_has_the_flag_and_no_admin_gate(self, usage_tree) -> None:
        """ORG-USAGE-3a: a plain member reads their own row, so the own read
        carries the flag and no admin right. The flag comes first."""
        pytest.importorskip("gateway.routes.admin", reason="gateway not installed")
        from gateway.routes.admin import me_router
        from gateway.routes.admin.usage import require_member_usage_flag

        for path in ("/auth/me/usage", "/auth/me/usage/status"):
            route = next(r for r in me_router.routes if getattr(r, "path", "") == path)
            deps = [d.call for d in route.dependant.dependencies]
            assert deps[0] is require_member_usage_flag, path
        fn = next(n for n in ast.walk(usage_tree)
                  if isinstance(n, ast.AsyncFunctionDef) and n.name == "my_usage")
        body = ast.unparse(fn)
        assert "require_admin_user" not in body and "AUDIT_READ" not in body
        # The member key of the SQL is the session email, never request input.
        assert "member=email" in body and "user.email" in body

    def test_the_status_check_runs_no_sql(self, usage_tree) -> None:
        """Fix round 1 (cost): the page asks the check on load, so it opens
        no session and reads no statement."""
        fn = next(n for n in ast.walk(usage_tree)
                  if isinstance(n, ast.AsyncFunctionDef) and n.name == "usage_status")
        body = ast.unparse(fn)
        assert "_tenant_session" not in body and "execute" not in body
        assert "_console_credits" not in body

    def test_the_own_status_check_runs_no_sql(self, usage_tree) -> None:
        """ORG-USAGE-3a fix round 1 (cost): the account menu asks the own check
        on each load of the shell, so it opens no session, reads no statement
        and makes no Console call."""
        fn = next(n for n in ast.walk(usage_tree)
                  if isinstance(n, ast.AsyncFunctionDef) and n.name == "my_usage_status")
        body = ast.unparse(fn)
        for name in ("_tenant_session", "execute", "_read_counts", "_own_credits",
                     "builds_by_member", "billing_read_on_console"):
            assert name not in body, name
        assert "_own_email(user)" in body

    def test_the_capability_is_in_the_closed_list(self) -> None:
        """§12.4: the report mints no grant word."""
        from acb_auth.permissions import CAPABILITIES

        assert "admin:audit:read" in CAPABILITIES

    def test_no_route_parameter_names_an_org_or_a_person(self) -> None:
        """R5 and R11: no query, path or body parameter names an org or a
        person. The report takes two dates only (ORG-USAGE-2b), and the other
        three routes take no parameter."""
        pytest.importorskip("gateway.routes.admin", reason="gateway not installed")
        from gateway.routes.admin import me_router, router

        routes = list(router.routes) + list(me_router.routes)
        dates = {"/admin/usage/members": {"start", "end"},
                 "/admin/usage/members.csv": {"start", "end"}}
        for path in ("/admin/usage/members", "/admin/usage/members.csv",
                     "/admin/usage/status", "/auth/me/usage", "/auth/me/usage/status"):
            route = next(r for r in routes if getattr(r, "path", "") == path)
            query = route.dependant.query_params
            assert {p.name for p in query} == dates.get(path, set()), path
            for param in query:
                assert param.field_info.annotation == date | None, (path, param.name)
            assert route.dependant.path_params == [], path
            assert route.dependant.body_params == [], path


class TestTheRange:
    """ORG-USAGE-2b (task 6260): the range rules mirror the Console door.

    **Mutations (R7)**, run on 2026-12-22. Each one turned a test red:

    * ``requested_window`` loses its 422 on the span: red
      ``test_a_span_over_the_maximum_is_422[366]`` and
      ``test_b_366_days_is_422_and_365_days_is_200`` (R8).
    * ``range_window`` makes ``hi`` midnight ON ``end``, one day early: red
      ``test_the_cut_is_midnight_in_india_on_both_edges`` and
      ``test_a_november_counts_its_30_days_only`` (R8).
    * Fix round 1: ``requested_window`` loses its two date bounds: red
      ``test_a_date_outside_the_bounds_is_422`` and the R8 case
      ``test_b_an_unanswerable_range_is_422_before_any_read[start=9999-12-31…]``.
    """

    @pytest.fixture(autouse=True)
    def _gateway(self) -> None:
        pytest.importorskip("gateway.routes.admin", reason="gateway not installed")

    def test_the_maximum_is_the_consoles_maximum(self, usage_tree) -> None:
        store = _constants(ast.parse(STORE.read_text(encoding="utf-8")))
        assert _constants(usage_tree)["USAGE_MAX_DAYS"] == store["USAGE_MAX_DAYS"] == 365

    def test_the_cut_is_midnight_in_india_on_both_edges(self) -> None:
        from datetime import datetime
        from zoneinfo import ZoneInfo

        from gateway.routes.admin.usage import range_window

        start, end, lo, hi = range_window(date(2025, 11, 1), date(2025, 11, 30))
        assert (start, end) == (date(2025, 11, 1), date(2025, 11, 30))
        assert lo.isoformat() == "2025-11-01T00:00:00+05:30"
        assert hi.isoformat() == "2025-12-01T00:00:00+05:30"
        utc = ZoneInfo("UTC")
        # 23:30 on 30 November in India is 18:00 UTC: inside.
        assert lo <= datetime(2025, 11, 30, 18, 0, tzinfo=utc) < hi
        # 00:10 on 1 December in India is 18:40 UTC on 30 November: outside.
        assert not datetime(2025, 11, 30, 18, 40, tzinfo=utc) < hi
        # 23:30 on 31 October in India is 18:00 UTC: outside, before the start.
        assert datetime(2025, 10, 31, 18, 0, tzinfo=utc) < lo
        # 00:10 on 1 November in India is 18:40 UTC on 31 October: inside.
        assert lo <= datetime(2025, 10, 31, 18, 40, tzinfo=utc)

    def test_the_default_and_the_range_share_one_cut(self, usage_tree) -> None:
        fn = next(n for n in ast.walk(usage_tree)
                  if isinstance(n, ast.FunctionDef) and n.name == "report_window")
        body = ast.unparse(fn)
        assert "range_window(" in body and "datetime.combine" not in body

    def test_no_dates_is_the_default_window(self) -> None:
        from datetime import datetime
        from zoneinfo import ZoneInfo

        from gateway.routes.admin.usage import report_window, requested_window

        now = datetime(2026, 12, 13, 20, 0, tzinfo=ZoneInfo("UTC"))
        assert requested_window(None, None, now) == report_window(now)

    @pytest.mark.parametrize("start,end", [
        (date(2025, 11, 1), None), (None, date(2025, 11, 30)),
    ])
    def test_only_one_date_is_422(self, start, end) -> None:
        from fastapi import HTTPException
        from gateway.routes.admin.usage import requested_window

        with pytest.raises(HTTPException) as err:
            requested_window(start, end)
        assert err.value.status_code == 422
        assert "both" in err.value.detail

    def test_an_end_before_the_start_is_422(self) -> None:
        from fastapi import HTTPException
        from gateway.routes.admin.usage import requested_window

        with pytest.raises(HTTPException) as err:
            requested_window(date(2025, 11, 30), date(2025, 11, 29))
        assert err.value.status_code == 422
        assert err.value.detail == "'end' is before 'start'"

    @pytest.mark.parametrize("days,refused", [(1, False), (365, False), (366, True)])
    def test_a_span_over_the_maximum_is_422(self, days, refused) -> None:
        from datetime import timedelta

        from fastapi import HTTPException
        from gateway.routes.admin.usage import requested_window

        start = date(2025, 1, 1)
        end = start + timedelta(days=days - 1)
        if refused:
            with pytest.raises(HTTPException) as err:
                requested_window(start, end)
            assert err.value.status_code == 422
            assert err.value.detail == "a range is at most 365 days"
        else:
            assert requested_window(start, end)[:2] == (start, end)

    @pytest.mark.parametrize("start,end,reason", [
        (date(9999, 12, 31), date(9999, 12, 31), "'end' is more than 365 days after today"),
        (date(1, 1, 1), date(1, 1, 2), "'start' is before 2000-01-01"),
        (date(1999, 12, 31), date(2000, 1, 1), "'start' is before 2000-01-01"),
        (date(2026, 12, 14), date(2027, 12, 15), "'end' is more than 365 days after today"),
    ])
    def test_a_date_outside_the_bounds_is_422(self, start, end, reason) -> None:
        """Fix round 1. Each of these was a 500. 13 December 2026 at 20:00
        UTC is 14 December in India, so the last day is 14 December 2027."""
        from datetime import datetime
        from zoneinfo import ZoneInfo

        from fastapi import HTTPException
        from gateway.routes.admin.usage import requested_window

        now = datetime(2026, 12, 13, 20, 0, tzinfo=ZoneInfo("UTC"))
        with pytest.raises(HTTPException) as err:
            requested_window(start, end, now)
        assert err.value.status_code == 422
        assert err.value.detail == reason

    @pytest.mark.parametrize("start,end", [
        (date(2000, 1, 1), date(2000, 1, 1)),
        (date(2026, 12, 15), date(2027, 12, 14)),
    ])
    def test_the_bound_itself_is_allowed(self, start, end) -> None:
        from datetime import datetime
        from zoneinfo import ZoneInfo

        from gateway.routes.admin.usage import RANGE_FIRST_DAY, requested_window

        assert date(2000, 1, 1) == RANGE_FIRST_DAY
        now = datetime(2026, 12, 13, 20, 0, tzinfo=ZoneInfo("UTC"))
        assert requested_window(start, end, now)[:2] == (start, end)

    def test_an_end_after_today_is_allowed_as_on_the_console(self) -> None:
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo

        from gateway.routes.admin.usage import requested_window

        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        start, end, _lo, _hi = requested_window(today, today + timedelta(days=10))
        assert (start, end) == (today, today + timedelta(days=10))

    def test_the_window_reports_the_real_span(self) -> None:
        from gateway.routes.admin.usage import _window_of

        assert _window_of(date(2025, 11, 1), date(2025, 11, 30)) == {
            "start": "2025-11-01", "end": "2025-11-30", "days": 30, "tz": "Asia/Kolkata"}
        assert _window_of(date(2025, 11, 30), date(2025, 11, 30))["days"] == 1

    @pytest.mark.parametrize("answered,usable", [(30, True), (7, False)])
    def test_the_credits_must_answer_the_real_span(self, monkeypatch, answered, usable) -> None:
        from gateway.routes.admin import usage

        async def _read(door: str, **_: Any) -> Any:
            return 200, {"rows": [{"member": "a@x.test", "credits": "1.5"}],
                         "windowDays": answered}

        monkeypatch.setattr(usage, "is_wired", lambda: True)
        monkeypatch.setattr(usage, "billing_read_on_console", _read)
        got = asyncio.run(usage._console_credits(
            "a@x.test", date(2025, 11, 1), date(2025, 11, 30)))
        assert (got is not None) is usable


class TestTheConsoleClientWindow:
    def _capture(self, monkeypatch) -> list[tuple[str, dict[str, Any]]]:
        import acb_auth.console_resolve as cr

        sent: list[tuple[str, dict[str, Any]]] = []

        async def _door(endpoint: str, payload: dict[str, Any], *, unavailable: Any) -> Any:
            sent.append((endpoint, payload))
            return 200, {"rows": [], "windowDays": 7}

        monkeypatch.setattr(cr, "is_wired", lambda: True)
        monkeypatch.setattr(cr, "_post_deployment_door", _door)
        return sent

    def test_the_window_goes_to_the_member_door_as_iso_days(self, monkeypatch) -> None:
        from acb_auth.console_resolve import billing_read_on_console

        sent = self._capture(monkeypatch)
        asyncio.run(billing_read_on_console(
            "usage_members", actor_email="a@x.test",
            window=(date(2026, 12, 7), date(2026, 12, 13))))
        assert sent == [("/registry/usage/members", {
            "actor_email": "a@x.test", "start": "2026-12-07", "end": "2026-12-13"})]

    def test_the_billing_page_sends_no_window(self, monkeypatch) -> None:
        from acb_auth.console_resolve import billing_read_on_console

        sent = self._capture(monkeypatch)
        asyncio.run(billing_read_on_console("usage_members", actor_email="a@x.test"))
        assert sent == [("/registry/usage/members", {"actor_email": "a@x.test"})]

    def test_a_window_on_another_door_raises_before_any_hop(self, monkeypatch) -> None:
        from acb_auth.console_resolve import billing_read_on_console

        sent = self._capture(monkeypatch)
        with pytest.raises(ValueError):
            asyncio.run(billing_read_on_console(
                "usage_apps", actor_email="a@x.test", scope="org",
                window=(date(2026, 12, 7), date(2026, 12, 13))))
        assert sent == []

    def test_the_own_read_sends_the_self_scope_and_the_window(self, monkeypatch) -> None:
        """ORG-USAGE-3a: the activity door takes the window with ``self``."""
        from acb_auth.console_resolve import billing_read_on_console

        sent = self._capture(monkeypatch)
        asyncio.run(billing_read_on_console(
            "usage_activity", actor_email="a@x.test", scope="self",
            window=(date(2026, 12, 7), date(2026, 12, 13))))
        assert sent == [("/registry/usage/activity", {
            "actor_email": "a@x.test", "scope": "self",
            "start": "2026-12-07", "end": "2026-12-13"})]

    def test_the_billing_activity_read_sends_no_window(self, monkeypatch) -> None:
        from acb_auth.console_resolve import billing_read_on_console

        sent = self._capture(monkeypatch)
        asyncio.run(billing_read_on_console("usage_activity", actor_email="a@x.test"))
        assert sent == [("/registry/usage/activity", {
            "actor_email": "a@x.test", "scope": "self"})]


class TestTheOwnRead:
    """ORG-USAGE-3a: one statement serves both routes, with the member fixed."""

    def test_each_statement_takes_the_member_key(self, usage_tree) -> None:
        consts = _constants(usage_tree)
        probe = "CAST(:member AS text) IS NULL"
        wants = {"ROSTER_SQL": 1, "QUESTIONS_SQL": 1, "TASKS_SQL": 1, "LAST_ACTIVE_SQL": 3}
        for name, count in wants.items():
            assert consts[name].count(probe) == count, name
            assert consts[name].count("= CAST(:member AS text)") == count, name

    def test_the_own_read_calls_the_one_reader(self, usage_tree) -> None:
        """No second query: both routes call ``_read_counts``."""
        src = USAGE.read_text(encoding="utf-8")
        assert src.count("await _read_counts(db, org_id, lo, hi") == 2
        assert src.count("text(QUESTIONS_SQL)") == 1
        assert src.count("text(LAST_ACTIVE_SQL)") == 1

    def test_the_own_credits_come_from_the_self_scope(self, usage_tree) -> None:
        fn = next(n for n in ast.walk(usage_tree)
                  if isinstance(n, ast.AsyncFunctionDef) and n.name == "_own_credits")
        body = ast.unparse(fn)
        assert "'usage_activity'" in body and "scope='self'" in body
        assert "usage_members" not in body

    def test_the_activity_page_is_the_consoles_page(self, usage_tree) -> None:
        store = _constants(ast.parse(STORE.read_text(encoding="utf-8")))
        assert _constants(usage_tree)["_ACTIVITY_PAGE"] == store["SPEND_PAGE_SIZE"]


USAGE_TABLE = _ROOT / "workbench/control_plane/src/app/settings/organization/lib/usageTable.ts"
BILLING_TS = _ROOT / "workbench/control_plane/src/app/settings/billing/lib/billing.ts"


def _row(email: str, name: str = "", *, status: str = "active", days: int = 0,
         questions: int = 0, credits: str | None = "0.0000", apps: tuple[str, ...] = (),
         last: str | None = None) -> dict[str, Any]:
    return {"email": email, "name": name, "status": status, "days_active": days,
            "questions": questions, "credits": credits, "apps": list(apps),
            "last_active": last}


def _report(rows: list[dict[str, Any]], *, available: bool = True) -> dict[str, Any]:
    """A report in the shape of ``_report``, with the totals of its rows."""
    members = [r for r in rows if r["status"] == "active"]
    shown = sum(Decimal(r["credits"] or "0") for r in rows)
    total = shown + Decimal("1.2500")
    return {
        "window": {"start": "2025-11-01", "end": "2025-11-30", "days": 30,
                   "tz": "Asia/Kolkata"},
        "rows": rows,
        "company": {
            "members": len(members),
            "used": sum(1 for r in members if r["days_active"] > 0),
            "questions": sum(r["questions"] for r in members),
            "credits": str(total.quantize(Decimal("0.0001"))) if available else None,
        },
        "rest": {"credits": "1.2500" if available else None},
        "ai": {"available": available},
    }


def _parse(text: str) -> list[list[str]]:
    import csv
    import io

    assert text.startswith("\ufeff"), "the file has no BOM"
    return list(csv.reader(io.StringIO(text[1:])))


class TestTheCsv:
    """ORG-USAGE-2c (task 6260): the CSV of the report, the hermetic half.

    The R8 half (``test_org_usage_r8.py``) reads the file from the real route
    and compares it with the JSON of the same range.

    **Mutations (R7)**, run on 2026-12-22. Each one turned a test red:

    * ``report_csv`` calls ``csv.writer`` itself, with no ``csv_cell`` guard:
      red ``test_a_formula_name_gets_a_leading_apostrophe`` and the R8
      ``test_csv_c_a_formula_name_is_guarded``.
    * ``CSV_HEADINGS`` and each member line gain an ``Email`` column: red
      ``test_the_headings_are_the_headings_of_the_tab`` and the R8
      ``test_csv_c_the_file_holds_the_rows_and_numbers_of_the_table``.
    * Fix round 1: ``attachment_headers`` uses ``match`` with ``^...$``, not
      ``fullmatch``: red ``test_an_unsafe_download_name_raises[a.csv\\n]``.
    * Fix round 1: ``_csv_order`` sorts by ``casefold()`` alone: red
      ``test_accented_names_sort_as_the_tab_sorts_them``.
    * Fix round 2: ``_name_key`` loses ``_LETTER_FOLD``: red the first seven
      cases of ``test_letters_that_nfkd_keeps_sort_as_the_tab_sorts_them``.
    * Task 6474: ``_name_key`` loses the Ð and ð entries and the U+00B7 drop:
      red the last four cases of the same test.
    * Task 6482, run on 2026-12-23: the rupee value of ``report_csv_rows``
      goes back to a half-even ``quantize`` of the exact Decimal: red the
      0.9685 and 1.4255 cases of ``test_the_csv_rupees_round_as_the_tab_rounds``.
    """

    @pytest.fixture(autouse=True)
    def _gateway(self) -> None:
        pytest.importorskip("gateway.routes.admin", reason="gateway not installed")

    def test_the_headings_are_the_headings_of_the_tab(self, usage_tree) -> None:
        """§12.8 (c): no column outside §12.3. The file holds the columns of
        ``USAGE_COLUMNS``, in its order, with its words."""
        from gateway.routes.admin.usage import CSV_HEADINGS, report_csv

        ts = USAGE_TABLE.read_text(encoding="utf-8")
        block = ts[ts.index("export const USAGE_COLUMNS"):]
        block = block[: block.index("];")]
        labels = tuple(re.findall(r'label:\s*"([^"]+)"', block))
        assert labels == CSV_HEADINGS == (
            "Member", "Days active", "Questions", "AI used", "Apps used", "Last active",
        )
        lines = _parse(report_csv(_report([_row("a@x.test", "Asha")])))
        assert tuple(lines[0]) == CSV_HEADINGS
        assert all(len(line) == len(CSV_HEADINGS) for line in lines)

    def test_the_rupee_rate_is_the_web_apps_rate(self) -> None:
        from gateway.routes.admin.usage import RUPEES_PER_CREDIT

        ts = BILLING_TS.read_text(encoding="utf-8")
        rate = re.search(r"export const RUPEES_PER_CREDIT\s*=\s*(\d+(?:\.\d+)?)", ts)
        assert rate and Decimal(rate.group(1)) == RUPEES_PER_CREDIT

    def test_the_lines_are_the_rows_then_the_rest_then_the_company(self) -> None:
        from gateway.routes.admin.usage import CSV_REST_WORDS, report_csv

        rows = [
            _row("b@x.test", "Bala", days=2, questions=5, credits="2.5000",
                 apps=("chat", "projects"), last="2025-11-30"),
            _row("i@x.test", "Ira", status="invited"),
            _row("a@x.test", "", days=1, questions=1, credits="0.2500", apps=("chat",),
                 last="2025-11-02"),
        ]
        lines = _parse(report_csv(_report(rows)))
        # The tab's default order: the set by name (an empty name reads as
        # the email), then the invited and suspended rows.
        assert lines[1] == ["a@x.test", "1", "1", "0.2500", "1", "2025-11-02"]
        assert lines[2] == ["Bala", "2", "5", "2.5000", "2", "2025-11-30"]
        assert lines[3] == ["Ira (invited)", "0", "0", "0.0000", "0", "Not in 90 days"]
        assert lines[4] == [CSV_REST_WORDS, "", "", "1.2500", "", ""]
        company = lines[5]
        assert company[0] == ("Company: 2 of 2 members used the app. 4.0000 credits for "
                              "the whole company (₹40.00)")
        assert company[1:] == ["", "6", "4.0000", "", ""]
        assert len(lines) == 6
        # The AI column adds up to the company total.
        assert sum(Decimal(line[3]) for line in lines[1:5]) == Decimal(company[3])

    def test_the_rupee_value_shows_only_on_the_company_line(self) -> None:
        from gateway.routes.admin.usage import report_csv

        lines = _parse(report_csv(_report([_row("b@x.test", "Bala", credits="2.5000")])))
        assert "₹" in lines[-1][0]
        assert not any("₹" in cell for line in lines[:-1] for cell in line)

    @pytest.mark.parametrize(("sent", "end"), [
        ("1.0000", "4.0000 credits for the whole company (₹4.00)"),
        (None, "4.0000 credits for the whole company"),
    ])
    def test_the_price_that_the_console_sent_wins(self, sent, end) -> None:
        """Task 7139. One saved price for the deployment, and no price: no rupees."""
        from gateway.routes.admin.usage import report_csv

        report = _report([])
        report["company"] |= {"credits": "4.0000", "inr_per_credit": sent}
        assert _parse(report_csv(report))[-1][0].endswith(end)

    @pytest.mark.parametrize("credits,rupees", [
        # Task 6482. Half-even on the exact Decimal gave 9.68 and 14.26.
        ("0.9685", "9.69"),
        ("1.4255", "14.25"),
        # An ordinary value, with no grouping comma.
        ("12345.6780", "123456.78"),
    ])
    def test_the_csv_rupees_round_as_the_tab_rounds(self, credits, rupees) -> None:
        from gateway.routes.admin.usage import report_csv, usage_rupees_text

        report = _report([])
        report["company"]["credits"] = credits
        words = _parse(report_csv(report))[-1][0]
        assert words.endswith(f"{credits} credits for the whole company (₹{rupees})")
        assert usage_rupees_text(credits).replace(",", "") == f"₹{rupees}"

    def test_accented_names_sort_as_the_tab_sorts_them(self) -> None:
        """Fix round 1. The tab sorts by ``localeCompare`` with ``sensitivity:
        "base"``. Its order for these names, read in node 22, is pinned here.
        A key of ``casefold()`` alone put "Émile" and "Öz" after "Zed"."""
        from gateway.routes.admin.usage import report_csv

        tab = ["_bot", "ada lovelace", "adalbert", "adam", "Émile", "Oscar", "Öz", "Zed"]
        shuffled = ["Zed", "Öz", "adam", "Émile", "_bot", "Oscar", "adalbert", "ada lovelace"]
        rows = [_row(f"m{i}@x.test", name) for i, name in enumerate(shuffled)]
        lines = _parse(report_csv(_report(rows)))
        assert [line[0] for line in lines[1:1 + len(tab)]] == tab

    @pytest.mark.parametrize("tab", [
        ["Ła", "Lars", "Łukasz", "Lz", "Mia"],
        ["Øa", "Oscar", "Øystein", "Oz", "Paul"],
        ["Đa", "Dan", "Đặng", "Dz", "Eve"],
        ["Adam", "Æsa", "Aez", "Af", "Bob"],
        # ICU sorts the dotless i (U+0131) after each i and before j.
        ["Ivan", "Izzy", "\u0131rmak", "Jo"],
        ["Gil", "Ħa", "Ħana", "Hugo", "Hz"],
        ["Odd", "Œdipe", "Oez", "Of", "Pia"],
        ["Stra", "Strass", "Strauß", "Strav"],
        # ICU sorts Þ after z, so the fold map has no Þ.
        ["Zed", "Zz", "Þóra"],
        # Task 6474. ICU sorts Ð (eth) as d, and it ignores the middle dot of
        # Ŀ and ŀ. Read in node 20 (ICU 78.2), for each list below:
        #   node -p 'LIST.sort((a,b)=>a.localeCompare(b,"en",{sensitivity:"base"}))'
        ["Guðrún", "Gudz", "Guex"],
        ["Da", "Ðe", "Dz", "Eve"],
        ["Ŀa", "Lb", "Ln", "Lz", "Mia"],
        ["Coŀa", "Colb", "Colz", "Com"],
    ])
    def test_letters_that_nfkd_keeps_sort_as_the_tab_sorts_them(self, tab) -> None:
        """Fix round 2. NFKD does not split these letters. Each order is what
        node 22 (ICU 78.3) gives with ``localeCompare`` and ``sensitivity:
        "base"``. Without ``_LETTER_FOLD``, the first seven sort after z. Without
        its eth entries and the U+00B7 drop, the last four are wrong."""
        from gateway.routes.admin.usage import report_csv

        rows = [_row(f"m{i}@x.test", name) for i, name in enumerate(reversed(tab))]
        lines = _parse(report_csv(_report(rows)))
        assert [line[0] for line in lines[1:1 + len(tab)]] == tab

    def test_unavailable_credits_are_empty_cells_and_no_rest_line(self) -> None:
        """``ai.available`` false: each credit cell is empty, never 0, and the
        rest line is gone, as on the tab."""
        from gateway.routes.admin.usage import CSV_REST_WORDS, report_csv

        rows = [_row("b@x.test", "Bala", days=2, questions=5, credits=None)]
        lines = _parse(report_csv(_report(rows, available=False)))
        assert lines[1] == ["Bala", "2", "5", "", "0", "Not in 90 days"]
        assert not any(line[0] == CSV_REST_WORDS for line in lines)
        assert lines[-1] == ["Company: 1 of 1 members used the app", "", "5", "", "", ""]

    @pytest.mark.parametrize("name", [
        '=HYPERLINK("https://evil.test","x")', "+1+cmd", "-2+3", "@SUM(A1)",
        "\t=cmd", "\r=cmd",
    ])
    def test_a_formula_name_gets_a_leading_apostrophe(self, name) -> None:
        """A name is member text. A cell that starts with ``=``, ``+``, ``-``,
        ``@``, a tab or a CR gets a leading ``'`` (``gateway.csv_export``)."""
        from gateway.routes.admin.usage import report_csv

        lines = _parse(report_csv(_report([_row("e@x.test", name)])))
        # The tab trims a name (``displayName``), and so does the file. The
        # guard still comes first on what is left.
        assert lines[1][0] == "'" + name.strip()

    def test_the_file_name_holds_the_two_days(self) -> None:
        from gateway.routes.admin.usage import csv_filename

        assert csv_filename(_report([])) == "usage-2025-11-01-to-2025-11-30.csv"

    @pytest.mark.parametrize("name", ['a".csv', "a b.csv", "a\r\nX: y.csv", "ü.csv", "",
                                      "a.csv\n", "\na.csv"])
    def test_an_unsafe_download_name_raises(self, name) -> None:
        from gateway.csv_export import attachment_headers

        with pytest.raises(ValueError):
            attachment_headers(name)
        assert attachment_headers("usage-2025-11-01-to-2025-11-30.csv") == {
            "Content-Disposition": 'attachment; filename="usage-2025-11-01-to-2025-11-30.csv"'
        }

    def test_both_forms_call_the_one_report(self, usage_tree) -> None:
        """The JSON and the CSV read the same rows: each route calls
        ``_report``, and only ``_report`` opens the session."""
        fns = {n.name: ast.unparse(n) for n in ast.walk(usage_tree)
               if isinstance(n, ast.AsyncFunctionDef)}
        for name in ("usage_members", "usage_members_csv"):
            assert "await _report(admin, start, end)" in fns[name], name
            assert "_tenant_session" not in fns[name], name
        assert "report_csv(report)" in fns["usage_members_csv"]
        assert "_tenant_session" in fns["_report"] and "requested_window" in fns["_report"]

    def test_the_csv_route_has_the_gates_of_the_report(self) -> None:
        from gateway.routes.admin import router
        from gateway.routes.admin.usage import require_member_usage_flag

        def deps(path: str) -> list[Any]:
            route = next(r for r in router.routes if getattr(r, "path", "") == path)
            return [d.call for d in route.dependant.dependencies]

        csv_deps = deps("/admin/usage/members.csv")
        assert csv_deps[0] is require_member_usage_flag
        assert len(csv_deps) == len(deps("/admin/usage/members"))


def test_the_r8_half_is_named_in_the_ci_skip_guard() -> None:
    """A skip of the R8 half is not a pass, so the guard must name it."""
    from tests.unit import _r8_lists as r8_lists

    assert "tests/unit/test_org_usage_r8.py" in r8_lists.must_run()
    assert "tests/unit/test_org_usage_self_r8.py" in r8_lists.must_run()


@pytest.mark.parametrize("path", ["/admin/usage/members", "/admin/usage/members.csv",
                                  "/admin/usage/status", "/auth/me/usage",
                                  "/auth/me/usage/status"])
def test_no_session_is_401(monkeypatch, path) -> None:
    """Fix round 2: a request with no session gets 401 from the app-wide
    guard, before the flag, the permission and any read."""
    pytest.importorskip("gateway.main", reason="gateway not installed")
    import httpx
    from acb_common import get_settings
    from gateway.main import app as gateway_app

    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "org-usage-internal-token")
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.setattr(get_settings(), "member_usage_orgs", "*", raising=False)

    async def _call() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.get(path)

    r = asyncio.run(_call())
    assert r.status_code == 401, (path, r.status_code, r.text[:200])


class TestTheVisitWriter:
    """ORG-USAGE-3b (task 6313): the one write of ``GET /auth/me``.

    The R8 half (``test_org_usage_self_r8.py``) pins (b) and (e) on a real
    database. This half pins the shape that a refactor can break and that a
    test on one day cannot see.
    """

    @pytest.fixture
    def me_consts(self) -> dict[str, Any]:
        return _constants(ast.parse(ME.read_text(encoding="utf-8")))

    def test_the_day_is_the_day_of_the_report(self, me_consts, usage_tree) -> None:
        assert me_consts["VISIT_TZ"] == _constants(usage_tree)["REPORT_TZ"]

    def test_the_write_is_one_guarded_update_of_the_session_member(self, me_consts) -> None:
        sql = " ".join(me_consts["VISIT_SQL"].split())
        assert sql.startswith("UPDATE app_user SET last_active_at = now() WHERE")
        assert "organization_id = CAST(:org AS uuid)" in sql
        assert "lower(email) = lower(:e)" in sql
        assert "status = 'active'" in sql
        # The guard: no row matches when the stamp is on today in India.
        assert "last_active_at IS NULL OR last_active_at < (date_trunc('day', " \
               "now() AT TIME ZONE CAST(:tz AS text)) AT TIME ZONE CAST(:tz AS text))" in sql
        # D120 owns org_membership.last_active_at.
        assert "org_membership" not in me_consts["VISIT_SQL"]

    def test_get_me_calls_the_writer_once_in_its_tenant_session(self) -> None:
        tree = ast.parse(ME.read_text(encoding="utf-8"))
        fn = next(n for n in ast.walk(tree)
                  if isinstance(n, ast.AsyncFunctionDef) and n.name == "get_me")
        body = ast.unparse(fn)
        assert body.count("await _stamp_visit(db, org_id, user)") == 1
        # Inside the one ``_tenant_session()`` block: no second connection site.
        assert body.count("_tenant_session()") == 1
        src = ME.read_text(encoding="utf-8")
        assert src.count("text(VISIT_SQL)") == 1
        writer = next(n for n in ast.walk(tree)
                      if isinstance(n, ast.AsyncFunctionDef) and n.name == "_stamp_visit")
        # The code of the writer, its docstring left out, names no Redis key.
        code = " ".join(ast.unparse(stmt) for stmt in writer.body[1:])
        assert "redis" not in code.lower()

    def test_the_writer_checks_the_flag_and_runs_in_a_savepoint(self) -> None:
        tree = ast.parse(ME.read_text(encoding="utf-8"))
        fn = next(n for n in ast.walk(tree)
                  if isinstance(n, ast.AsyncFunctionDef) and n.name == "_stamp_visit")
        body = ast.unparse(fn)
        assert "member_usage_allowed(user.organization_id)" in body
        assert "user.access.is_active" in body
        assert "db.begin_nested()" in body
        # The flag check comes before the statement.
        assert body.index("member_usage_allowed") < body.index("text(VISIT_SQL)")


class TestTheWriterOffTheFlag:
    """Hermetic (c): off the flag, the writer runs no statement.

    The double records each savepoint before it raises. The writer catches
    every error and answers False, so ``is False`` alone proves nothing
    (review round 3). Each test asserts that ``ran`` stays empty.
    """

    def _user(self, org: str, active: bool = True) -> Any:
        from types import SimpleNamespace

        return SimpleNamespace(email="a@x.test", organization_id=org,
                               access=SimpleNamespace(is_active=active),
                               agent=None, sandbox=None, run_agent=None)

    class _Db:
        def __init__(self) -> None:
            self.ran: list[str] = []

        def begin_nested(self) -> Any:
            self.ran.append("begin_nested")
            raise AssertionError("the writer opened a savepoint")

    @pytest.mark.parametrize("field,value", [("agent", object()), ("sandbox", object()),
                                             ("run_agent", "builder")])
    def test_an_agent_path_runs_no_statement(self, monkeypatch, field, value) -> None:
        """Round 2 of review: each agent path is skipped, with the flag on."""
        pytest.importorskip("gateway.routes.admin", reason="gateway not installed")
        from acb_common import get_settings
        from gateway.routes.admin import me

        monkeypatch.setattr(get_settings(), "member_usage_orgs", "*", raising=False)
        user = self._user("org-a")
        setattr(user, field, value)
        db = self._Db()
        assert asyncio.run(me._stamp_visit(db, "org-a", user)) is False
        assert db.ran == [], field

    def test_a_human_request_opens_the_savepoint(self, monkeypatch) -> None:
        """Positive control: with no agent marker and the flag on, the double
        sees the savepoint. So an empty ``ran`` above means a skip."""
        pytest.importorskip("gateway.routes.admin", reason="gateway not installed")
        from acb_common import get_settings
        from gateway.routes.admin import me

        monkeypatch.setattr(get_settings(), "member_usage_orgs", "*", raising=False)
        db = self._Db()
        assert asyncio.run(me._stamp_visit(db, "org-a", self._user("org-a"))) is False
        assert db.ran == ["begin_nested"]

    @pytest.mark.parametrize("flag,active", [("", True), ("other-org", True), ("*", False)])
    def test_no_statement_runs(self, monkeypatch, flag, active) -> None:
        pytest.importorskip("gateway.routes.admin", reason="gateway not installed")
        from acb_common import get_settings
        from gateway.routes.admin import me

        monkeypatch.setattr(get_settings(), "member_usage_orgs", flag, raising=False)
        db = self._Db()
        out = asyncio.run(me._stamp_visit(db, "org-a", self._user("org-a", active)))
        assert out is False
        assert db.ran == []
