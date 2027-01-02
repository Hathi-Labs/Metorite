"""NS-3 slice A — GET /shell/needs, the needs feed (navigation_shell.md §7.2).

The route reuses each app's OWN authorized read. Those reads have their own
suites, and the R8 half of this one is `test_shell_needs_r8.py`. So this file
fences only what the shell adds, and each case is written so a wrong build
fails it:

* **The app's feature gate, again** (one negative case per provider). The gate
  sits on each app's router, so a direct call skips it unless the provider
  checks. A member without the app gets no row, the source reads ``absent``,
  and the app's function is never called.
* **Another member's rows never arrive.** The fakes answer by the member they
  are handed, so a provider that widened the member, or read a mailbox the
  member does not own, would show the other member's row.
* **The order and the caps** of the contract.
* **A failing app is left out**, and its source reads ``failed``. One failing
  mailbox costs only its own rows.
* **The calls stay in step** with the app functions they call.
* **The two app reads are bounded and reuse the app's rule** (the lens read
  and the email read, by their SQL text). R8 runs them for real.
* **Approvals (slice C)** reads the queue of the bound tenant, through the
  broker's own ``read_pending``. The fake stands in for the tenant SESSION,
  so the real read runs, and a database error reaches the feed as
  ``failed``. Only an org admin who holds ``feature:approvals`` gets a row
  (owner decision, 2026-10-10). A member with ``feature:*`` who is not an
  admin gets none, and the broker is never called. A row has no act, opens
  ``/approvals``, and never pushes the member's own work out of the feed.
"""

from __future__ import annotations

import asyncio
import inspect
import re
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from urllib.parse import parse_qs, urlsplit

import pytest
from acb_auth.permissions import EffectiveAccess
from acb_auth.roles import UserContext, UserRole
from fastapi import HTTPException
from gateway.routes.email import digest
from gateway.routes.email.digest import needs_reply_threads as _real_needs_reply_threads
from gateway.routes.projects import personal
from gateway.routes.projects.notifications import (
    list_notifications as _real_list_notifications,
)
from gateway.routes.projects.personal import my_due_tasks as _real_my_due_tasks
from gateway.routes.shell import needs as shell

ME = "member@customer.example"
OTHER = "other@customer.example"
ORG = "org-mine"
ORG_OTHER = "org-other"
#: The suite's one instant. It is FIXED, and the ``fakes`` fixture freezes the
#: route's clock (``shell._now``) to it, so the rows and the route's split
#: agree. This was ``datetime.now(UTC)`` at import, against the route's real
#: clock at run time. CI imports at collection and ran this file 26 minutes
#: later, at 23:42 UTC, past ``LATER_TODAY``. So "t-soon" read overdue and the
#: order test failed (#920, #948). This is 23:42 UTC, the failing instant.
NOW = datetime(2026, 10, 12, 23, 42, tzinfo=UTC)


def _tomorrow(now: datetime) -> datetime:
    """The start of the UTC day after *now*: the fake lens read's bound."""
    return datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), tzinfo=UTC)


def _later_today(now: datetime) -> datetime:
    """Halfway from *now* to the end of its UTC day: due today, and not yet."""
    return now + (_tomorrow(now) - now) / 2


LATER_TODAY = _later_today(NOW)


def member(*features: str, email: str = ME) -> UserContext:
    return UserContext(
        email=email,
        role=UserRole.EMPLOYEE,
        access=EffectiveAccess(role_granted=frozenset(f"feature:{f}" for f in features)),
    )


ALL = ("projects", "email")


def admin(*features: str, email: str = ME) -> UserContext:
    """An org admin: the admin test of ``routes/shell/intent.py``, plus the
    features named. The approvals source needs both."""
    return UserContext(
        email=email,
        role=UserRole.EMPLOYEE,
        access=EffectiveAccess(role_granted=frozenset(
            {*(f"feature:{f}" for f in features), shell.ADMIN_PERMISSION})),
    )


def everything_but_admin(email: str = ME) -> UserContext:
    """A member as migration 207 makes one: ``feature:*``, and no admin."""
    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=EffectiveAccess(role_granted=frozenset({"feature:*"})),
    )


def _task(task_id: str, title: str, due: datetime | None, project: str = "Hardware",
          disposition: str = "NEXT") -> dict:
    return {"id": task_id, "title": title, "project_name": project,
            "due_at": due.isoformat() if due else None, "completed_at": None,
            "disposition": disposition}


def _thread(tid: str, mid: str, subject: str, at: datetime) -> dict:
    return {"thread_id": tid, "message_id": mid, "subject": subject,
            "who": "Priya Sharma", "last_message_at": at.isoformat()}


class Fakes:
    """Stand-ins for the app functions. Each answers by the member it is
    handed, as the real one does, and records who called it. The two bounded
    reads keep their real contract: due before tomorrow and the oldest
    deadline first, and the longest wait first, each up to ``limit``."""

    def __init__(self, now: datetime = NOW) -> None:
        #: The instant every row is built from. The fixture freezes the
        #: route's clock to it (``_install``).
        self.now = now
        self.tomorrow = _tomorrow(now)
        later_today = _later_today(now)
        self.calls: list[tuple[str, object, dict]] = []
        #: The pending actions, by organization. The broker reads the
        #: tenant the request bound, so the fake does too.
        self.pending: dict[str, list[dict]] = {
            ORG: [
                {"id": "pa-new", "actor": "agent:email-assistant",
                 "action": "crm.zoho_update", "target": "lead:z-1",
                 "payload": {"args": {}}, "status": "pending",
                 "created_at": now - timedelta(minutes=10)},
                {"id": "pa-old", "actor": "user:priya@customer.example",
                 "action": "whatsapp.broadcast", "target": "account:wa-1",
                 "payload": {"targets": [{"chat_id": "c1"}, {"chat_id": "c2"}]},
                 "status": "pending", "created_at": now - timedelta(hours=3)},
            ],
            ORG_OTHER: [
                {"id": "pa-theirs", "actor": "agent:other", "action": "crm.zoho_delete",
                 "target": "lead:z-9", "payload": {}, "status": "pending",
                 "created_at": now},
            ],
        }
        self.active = 0
        self.max_active = 0
        self.fail: dict[str, BaseException] = {}
        self.fail_mailbox: dict[str, BaseException] = {}
        self.slow_mailbox: set[str] = set()
        self.tasks: dict[str, list[dict]] = {
            ME: [
                _task("t-late", "Ship the extruder", now - timedelta(days=1)),
                _task("t-old", "File the VAT return", now - timedelta(days=3)),
                _task("t-soon", "Call the supplier", later_today),
                _task("t-next", "Plan the launch", now + timedelta(days=3)),
            ],
            OTHER: [_task("t-theirs", "Their private overdue task", now - timedelta(days=1))],
        }
        self.notes: dict[str, list[dict]] = {
            ME: [
                {"id": "n-1", "task_id": "t-9", "kind": "assigned", "actor": "priya@x.test",
                 "task_title": "Fix the hopper", "task_number": 12, "excerpt": None,
                 "created_at": now - timedelta(hours=5)},
                {"id": "n-2", "task_id": "t-8", "kind": "mention", "actor": "agent:builder",
                 "task_title": "Wire the sensor", "task_number": None,
                 "excerpt": "Can you check this?", "created_at": now - timedelta(hours=1)},
            ],
            OTHER: [{"id": "n-theirs", "task_id": "t-7", "kind": "comment", "actor": ME,
                     "task_title": "Their notification", "task_number": 3, "excerpt": None,
                     "created_at": now}],
        }
        self.accounts: dict[str, list[dict]] = {
            ME: [{"id": "a-mine", "in_all_inboxes": True},
                 {"id": "a-separate", "in_all_inboxes": False}],
            OTHER: [{"id": "a-theirs", "in_all_inboxes": True}],
        }
        self.threads: dict[str, list[dict]] = {
            "a-mine": [
                _thread("th-new", "m-new", "Invoice March", now - timedelta(hours=1)),
                _thread("th-old", "m-old", "Quote for 40 units", now - timedelta(days=4)),
            ],
            "a-separate": [_thread("th-sep", "m-sep", "Board papers", now)],
            "a-theirs": [_thread("th-theirs", "m-theirs", "Their secret", now)],
        }

    async def _enter(self, name: str, user: object, kwargs: dict) -> None:
        self.calls.append((name, user, kwargs))
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        await asyncio.sleep(0.005)
        self.active -= 1
        if name in self.fail:
            raise self.fail[name]

    async def my_due_tasks(self, user, *, limit):
        await self._enter("my_due_tasks", user, {"user": user, "limit": limit})
        due = [t for t in self.tasks.get(user.email, [])
               if t["due_at"] and datetime.fromisoformat(t["due_at"]) < self.tomorrow]
        due.sort(key=lambda t: t["due_at"])
        # ⚠️ No SOMEDAY filter here, on purpose: the provider's own check of
        # the row's disposition is what this suite fences.
        return {"rows": due[:limit], "today": self.now.date().isoformat(),
                "timezone": "UTC"}

    async def list_notifications(self, **kw):
        await self._enter("list_notifications", kw["user"], kw)
        rows = self.notes.get(kw["user"].email, [])
        return {"rows": rows[: kw["page"].limit], "total": len(rows),
                "unread": {"total": len(rows), "mentions": 0}}

    async def feed_mailboxes(self, user):
        await self._enter("feed_mailboxes", user, {"user": user})
        return [dict(a) for a in self.accounts.get(user.email, [])]

    async def list_accounts(self, **kw):
        # The feed must not call it: it counts the unread mail of every
        # mailbox, and the feed threw that count away.
        await self._enter("list_accounts", kw["user"], kw)
        raise AssertionError("the needs feed reads feed_mailboxes, not list_accounts")

    async def needs_reply_count(self, user, account_id):
        await self._enter("needs_reply_count", user, {"user": user, "account_id": account_id})
        owned = {a["id"] for a in self.accounts.get(user.email, [])}
        if account_id not in owned:
            raise HTTPException(status_code=404, detail="Account not found")
        return len(self.threads.get(account_id, []))

    @contextmanager
    def tenant_session(self, org=None):
        """``acb_graph.tenant_session``: the broker's REAL ``read_pending``
        runs on it. It answers the bound org's rows by the read's own
        contract, the oldest first and ``:limit`` rows, and records the SQL."""
        fakes = self

        class _Session:
            def execute(self, stmt, params=None):
                sql = " ".join(str(stmt).split())
                fakes.calls.append(("read_pending", None,
                                    {"org": org, "sql": sql, **(params or {})}))
                time.sleep(0.005)  # a read takes time, as the async fakes do
                if "read_pending" in fakes.fail:
                    raise fakes.fail["read_pending"]
                rows = sorted(fakes.pending.get(org or "", []), key=lambda r: r["created_at"])
                rows = [dict(r) for r in rows[: params["limit"]]]
                return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: rows))

        yield _Session()

    async def needs_reply_threads(self, user, account_id, limit):
        await self._enter("needs_reply_threads", user,
                          {"user": user, "account_id": account_id, "limit": limit})
        if account_id in self.slow_mailbox:
            await asyncio.sleep(5)
        if account_id in self.fail_mailbox:
            raise self.fail_mailbox[account_id]
        owned = {a["id"] for a in self.accounts.get(user.email, [])}
        if account_id not in owned:
            # The real read's owner check answers 404 for this.
            raise HTTPException(status_code=404, detail="Account not found")
        rows = sorted(self.threads.get(account_id, []), key=lambda t: t["last_message_at"])
        return rows[:limit]


def _freeze(monkeypatch, instant: datetime) -> None:
    """The route's one clock (``shell._now``) answers *instant*.

    ``TestTheClock`` fences that the route reads no other clock.
    """
    monkeypatch.setattr(shell, "_now", lambda: instant)


@pytest.fixture()
def fakes(monkeypatch) -> Fakes:
    return _install(monkeypatch, Fakes())


def _install(monkeypatch, f: Fakes) -> Fakes:
    """Swap the app functions for *f*, and freeze the route's clock to
    ``f.now``, the instant its rows are built from."""
    _freeze(monkeypatch, f.now)
    import gateway.routes.email.transport.accounts as accounts
    import gateway.routes.projects.notifications as notifications

    monkeypatch.setattr(personal, "my_due_tasks", f.my_due_tasks)
    monkeypatch.setattr(notifications, "list_notifications", f.list_notifications)
    monkeypatch.setattr(accounts, "list_accounts", f.list_accounts)
    monkeypatch.setattr(accounts, "feed_mailboxes", f.feed_mailboxes)
    monkeypatch.setattr(digest, "needs_reply_threads", f.needs_reply_threads)
    monkeypatch.setattr(digest, "needs_reply_count", f.needs_reply_count)
    import acb_graph

    monkeypatch.setattr(acb_graph, "tenant_session", f.tenant_session)
    return f


def run(user: UserContext, limit: int = shell.DEFAULT_LIMIT, org: str | None = ORG) -> dict:
    """The route, with ``org`` bound the way the auth dependency binds it."""
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    async def _go() -> dict:
        token = bind_tenant(org) if org else clear_tenant()
        try:
            return await shell.shell_needs(limit=limit, user=user)
        finally:
            release_tenant(token)

    return asyncio.run(_go())


def ids(answer: dict) -> list[str]:
    return [i["id"] for i in answer["items"]]


class TestTheFeatureGate:
    """One negative case per provider: no feature, no call, no row."""

    def test_a_member_without_projects_gets_no_task_and_no_notification(self, fakes):
        answer = run(member("email"))
        assert answer["sources"]["tasks"] == "absent"
        assert answer["sources"]["projects"] == "absent"
        assert {i["app"] for i in answer["items"]} == {"email"}
        called = {name for name, _, _ in fakes.calls}
        assert not called & {"my_due_tasks", "list_notifications"}

    def test_a_member_without_email_gets_no_mail(self, fakes):
        answer = run(member("projects"))
        assert answer["sources"]["email"] == "absent"
        assert "email" not in {i["app"] for i in answer["items"]}
        assert not {name for name, _, _ in fakes.calls} & {"feed_mailboxes",
                                                            "needs_reply_threads"}

    def test_the_tasks_provider_checks_projects_not_tasks(self, fakes):
        # `feature:tasks` shows the pane. The lens router demands `projects`.
        answer = run(member("tasks", "email"))
        assert answer["sources"]["tasks"] == "absent"
        assert not [i for i in answer["items"] if i["app"] == "tasks"]

    def test_a_member_with_no_app_gets_nothing(self, fakes):
        answer = run(member())
        assert answer == {"count": 0, "total": 0, "items": [], "totals": {}, "capped": [],
                          "sources": {"tasks": "absent", "reminders": "absent", "studio": "absent",
                                      "approvals": "absent", "projects": "absent",
                                      "email": "absent", "providers": "absent",
                                      "integrations": "absent", "studio_timers": "absent",
                                      "studio_connections": "absent", "mcp_health": "absent",
                                     "whatsapp_invite": "absent",
                                      "whatsapp_numbers": "absent",
                                      "own_mailboxes": "absent", "own_calendars": "absent", "own_agents": "absent",
                                      "crm_forms": "absent"}}
        assert fakes.calls == []

    def test_a_member_without_approvals_gets_no_pending_action(self, fakes):
        # NS-3 done-when 3. The queue has no approver column, so the gate of
        # `routes/actions.py` is the only thing that keeps a member out.
        answer = run(member(*ALL))
        assert answer["sources"]["approvals"] == "absent"
        assert not [i for i in answer["items"] if i["app"] == "approvals"]
        assert not [i for i in ids(answer) if i.startswith("approvals:")]
        assert "read_pending" not in {name for name, _, _ in fakes.calls}

    def test_a_member_with_every_feature_who_is_not_an_admin_gets_no_approval(self, fakes):
        # The P1 of round 2. Migration 207 grants `feature:*` to `member` and
        # `manager`, and it covers `feature:approvals`. So the feature alone
        # would put the org's whole queue on every member's My Day.
        answer = run(everything_but_admin())
        assert answer["sources"]["approvals"] == "absent"
        assert not [i for i in answer["items"] if i["app"] == "approvals"]
        assert "read_pending" not in {name for name, _, _ in fakes.calls}
        assert answer["sources"]["tasks"] == "ok"  # non-vacuity: the rest ran

    def test_an_admin_without_the_feature_gets_no_approval(self, fakes):
        answer = run(admin(*ALL))
        assert answer["sources"]["approvals"] == "absent"
        assert "read_pending" not in {name for name, _, _ in fakes.calls}

    def test_an_admin_with_the_feature_gets_the_queue(self, fakes):
        answer = run(admin("approvals"))
        assert answer["sources"]["approvals"] == "ok"
        assert ids(answer) == ["approvals:pa-old", "approvals:pa-new"]

    def test_the_approvals_provider_checks_the_feature_of_the_actions_route(self):
        # The feature that `routes/actions.py`'s router demands, read from it.
        from gateway.routes import actions

        gate = actions.router.dependencies[0].dependency
        held = [c.cell_contents for c in (gate.__closure__ or ())]
        assert "feature:approvals" in held
        assert shell.PROVIDERS["approvals"][0] == "approvals"

    def test_the_admin_test_is_the_one_intent_and_auth_me_use(self):
        # Reused, never copied: `routes/shell/intent.py` owns the string, and
        # `GET /auth/me` reports the same test as `is_admin`.
        from gateway.routes.shell import intent

        assert shell.ADMIN_PERMISSION is intent.ADMIN_PERMISSION
        assert "approvals" in shell.ADMIN_SOURCES

    def test_the_approvals_provider_runs_last(self):
        # A slow sync pool must not spend the budget of the member's own work.
        assert list(shell.PROVIDERS)[-1] == "approvals"

    def test_a_signed_out_caller_is_refused(self, fakes):
        anon = UserContext(email=None, role=UserRole.EMPLOYEE)
        with pytest.raises(HTTPException) as e:
            run(anon)
        assert e.value.status_code == 401


class TestAnotherMembersRowsNeverArrive:
    def test_another_members_private_task_never_appears(self, fakes):
        answer = run(member(*ALL))
        assert "tasks:t-theirs" not in ids(answer)
        assert all(u.email == ME for name, u, _ in fakes.calls if name == "my_due_tasks")

    def test_another_members_notification_never_appears(self, fakes):
        answer = run(member(*ALL))
        assert "projects:n-theirs" not in ids(answer)
        assert all(u.email == ME for name, u, _ in fakes.calls
                   if name == "list_notifications")

    def test_another_members_mailbox_is_never_read(self, fakes):
        answer = run(member(*ALL))
        assert not [i for i in ids(answer) if i.startswith("email:a-theirs:")]
        asked = [kw["account_id"] for name, _, kw in fakes.calls
                 if name == "needs_reply_threads"]
        assert asked == ["a-mine"], "only the mailboxes the member's own list returns"

    def test_a_separate_mailbox_is_left_out(self, fakes):
        # D-EM-30: a separate mailbox leaves every read of more than one mailbox.
        answer = run(member(*ALL))
        assert not [i for i in ids(answer) if i.startswith("email:a-separate:")]

    def test_each_app_function_gets_this_requests_member(self, fakes):
        user = member(*ALL)
        run(user)
        assert fakes.calls and all(u is user for _, u, _ in fakes.calls)

    def test_another_orgs_pending_action_never_appears(self, fakes):
        answer = run(admin(*ALL, "approvals"))
        assert answer["sources"]["approvals"] == "ok"
        got = [i for i in ids(answer) if i.startswith("approvals:")]
        assert got == ["approvals:pa-old", "approvals:pa-new"]
        assert "approvals:pa-theirs" not in ids(answer)
        # The broker read the tenant this request bound, and no other.
        assert [kw["org"] for n, _, kw in fakes.calls if n == "read_pending"] == [ORG]

    def test_the_other_org_sees_its_own_queue_and_not_mine(self, fakes):
        # Non-vacuity: the row held out above is real for its own org.
        assert ids(run(admin("approvals"), org=ORG_OTHER)) == ["approvals:pa-theirs"]

    def test_with_no_tenant_bound_no_pending_action_arrives(self, fakes):
        answer = run(admin("approvals"), org=None)
        assert answer["items"] == []


class TestTheAnswer:
    def test_the_rows_in_the_contracts_order(self, fakes):
        assert ids(run(admin(*ALL, "approvals"))) == [
            # overdue, oldest first
            "tasks:t-old", "tasks:t-late",
            # approvals, the longest wait first: an agent's work waits on it
            "approvals:pa-old", "approvals:pa-new",
            # due today
            "tasks:t-soon",
            # notification, newest first
            "projects:n-2", "projects:n-1",
            # needs reply, the person waiting longest first
            "email:a-mine:th-old", "email:a-mine:th-new",
        ]

    def test_a_task_due_today_but_not_yet_is_due_today(self, fakes):
        rows = {i["id"]: i for i in run(member(*ALL))["items"]}
        assert rows["tasks:t-soon"]["kind"] == "due_today"
        assert rows["tasks:t-late"]["kind"] == "overdue"
        assert "tasks:t-next" not in rows

    def test_a_someday_task_is_not_a_need_and_a_waiting_one_is(self, fakes):
        # Someday is the member's deliberate "not now". An overdue
        # waiting-for is a cue to chase someone, so it stays.
        fakes.tasks[ME] += [
            _task("t-someday", "Learn the cello", NOW - timedelta(days=2),
                  disposition="SOMEDAY"),
            _task("t-waiting", "Quote from Priya", NOW - timedelta(days=2),
                  disposition="WAITING"),
        ]
        got = ids(run(member(*ALL)))
        assert "tasks:t-someday" not in got
        assert "tasks:t-waiting" in got

    def test_a_reference_task_is_not_a_need(self, fakes):
        # Reference is information, not an action, so a due date on it is
        # no reason to ask the member for anything.
        fakes.tasks[ME].append(_task("t-reference", "Supplier price list",
                                     NOW - timedelta(days=2), disposition="REFERENCE"))
        assert "tasks:t-reference" not in ids(run(member(*ALL)))

    def test_the_feed_takes_its_hidden_set_from_the_lens(self):
        # One owner: the lens's NOT_NOW_DISPOSITIONS. The feed's check and
        # the lens's SQL both come from it, so they cannot disagree.
        assert frozenset(personal.NOT_NOW_DISPOSITIONS) == shell.HIDDEN_DISPOSITIONS
        assert {"SOMEDAY", "REFERENCE"} <= shell.HIDDEN_DISPOSITIONS
        assert "WAITING" not in shell.HIDDEN_DISPOSITIONS

    def test_the_shape_of_each_kind(self, fakes):
        rows = {i["id"]: i for i in run(member(*ALL))["items"]}
        assert rows["tasks:t-old"] == {
            "id": "tasks:t-old", "app": "tasks", "kind": "overdue",
            "title": "File the VAT return", "detail": "Hardware",
            "href": "/projects?task=t-old", "at": rows["tasks:t-old"]["at"],
            "act": "done", "act_ref": "t-old"}
        assert rows["projects:n-1"] == {
            "id": "projects:n-1", "app": "projects", "kind": "notification",
            "title": "priya assigned you #12 Fix the hopper", "detail": None,
            "href": "/projects?task=t-9", "at": rows["projects:n-1"]["at"],
            "act": "read", "act_ref": "n-1"}
        assert rows["projects:n-2"]["title"] == "builder mentioned you on Wire the sensor"
        assert rows["projects:n-2"]["detail"] == "Can you check this?"
        assert rows["email:a-mine:th-old"] == {
            "id": "email:a-mine:th-old", "app": "email", "kind": "needs_reply",
            "title": "Quote for 40 units", "detail": "From Priya Sharma",
            "href": "/email?email=m-old&account=a-mine",
            "at": rows["email:a-mine:th-old"]["at"], "act": None, "act_ref": None}
        for row in rows.values():
            assert datetime.fromisoformat(row["at"]).tzinfo is not None

    def test_the_shape_of_an_approval(self, fakes):
        rows = {i["id"]: i for i in run(admin(*ALL, "approvals"))["items"]}
        assert rows["approvals:pa-new"] == {
            "id": "approvals:pa-new", "app": "approvals", "kind": "approval",
            "title": "Change a record in Zoho CRM",
            "detail": "Proposed by the email assistant agent",
            "href": "/approvals", "at": rows["approvals:pa-new"]["at"],
            # Approving runs an outward write, so My Day never does it in
            # one click. The member reads the proposal in Approvals.
            "act": None, "act_ref": None}
        assert rows["approvals:pa-old"]["title"] == "Send a WhatsApp broadcast to 2 chats"
        assert rows["approvals:pa-old"]["detail"] == "Proposed by priya"
        assert datetime.fromisoformat(rows["approvals:pa-old"]["at"]).tzinfo is not None

    @pytest.mark.parametrize(("action", "actor", "title", "detail"), [
        ("app.publish_review", "app:invoices", "Review an app before it publishes",
         "Proposed by the invoices app"),
        ("app.mail_send", "app:invoices:me@x.test", "Run mail send for an app",
         "Proposed by the invoices app"),
        ("workflow.resume_run", "workflow:Onboarding", "Resume a paused workflow",
         "Proposed by the Onboarding workflow"),
        ("workflow.resume_run", "workflow:0b6f7d4e-2c1a-4f7e-9d3b-1a2b3c4d5e6f",
         "Resume a paused workflow", "Proposed by a workflow"),
        ("crm.zoho_create", "crm:zoho-sync", "Create a record in Zoho CRM",
         "Proposed by the Zoho CRM sync"),
        ("zoho.email", "", "Zoho email", "Proposed by Somebody"),
    ])
    def test_each_action_reads_as_plain_words_and_prints_no_id(
        self, fakes, action, actor, title, detail,
    ):
        fakes.pending[ORG] = [{"id": "pa-1", "actor": actor, "action": action,
                               "target": "lead:0b6f7d4e", "payload": {},
                               "status": "pending", "created_at": NOW}]
        row = run(admin("approvals"))["items"][0]
        assert (row["title"], row["detail"]) == (title, detail)
        assert "0b6f7d4e" not in row["title"] + row["detail"]

    def test_the_count_is_the_length_of_the_list(self, fakes):
        answer = run(member(*ALL))
        assert answer["count"] == len(answer["items"]) == 7
        # RM-2b: `reminders` is a needs source, absent while the flag is off.
        assert answer["sources"] == {"tasks": "ok", "reminders": "absent", "studio": "absent",
                                     "approvals": "absent", "projects": "ok",
                                     "email": "ok", "providers": "absent",
                                     "integrations": "absent", "studio_timers": "absent",
                                     "studio_connections": "absent", "mcp_health": "absent",
                                     "whatsapp_invite": "absent",
                                     "whatsapp_numbers": "absent",
                                     "own_mailboxes": "absent", "own_calendars": "absent", "own_agents": "absent",
                                     "crm_forms": "absent"}


class TestTheClock:
    """The rows and the route's overdue split read ONE instant (#920, #948).

    The suite built its rows from the import-time clock, and the route split
    them by the run-time clock. A run that came late enough in the UTC day
    called "due today, and not yet" overdue. So the order holds at each
    instant below, and the route reads no clock but ``_now``.
    """

    @pytest.mark.parametrize("instant", [
        datetime(2026, 10, 12, 23, 42, tzinfo=UTC),       # the CI failure (#948)
        datetime(2026, 10, 12, 23, 59, 59, tzinfo=UTC),   # one second to UTC midnight
        datetime(2026, 10, 13, 0, 0, 1, tzinfo=UTC),      # one second after it
        datetime(2026, 10, 12, 18, 29, 59, tzinfo=UTC),   # one second to IST midnight
        datetime(2026, 10, 12, 18, 31, tzinfo=UTC),       # just after IST midnight
        datetime(2026, 10, 31, 23, 59, 30, tzinfo=UTC),   # month end
    ], ids=["23:42Z", "23:59:59Z", "00:00:01Z", "18:29:59Z", "18:31Z", "month-end"])
    def test_the_contracts_order_holds_at_every_instant(self, monkeypatch, instant):
        _install(monkeypatch, Fakes(now=instant))
        assert ids(run(admin(*ALL, "approvals"))) == [
            "tasks:t-old", "tasks:t-late", "approvals:pa-old", "approvals:pa-new",
            "tasks:t-soon", "projects:n-2", "projects:n-1",
            "email:a-mine:th-old", "email:a-mine:th-new",
        ]

    def test_the_split_follows_the_routes_clock(self, monkeypatch, fakes):
        # Non-vacuity: the freeze reaches the split, for a read that gives no
        # date. Past the hour of t-soon it stays due today (RX-5). One minute
        # into the next UTC day, the route calls it overdue.
        real = fakes.my_due_tasks

        async def no_date(user, *, limit):
            answer = await real(user, limit=limit)
            return {"rows": answer["rows"], "timezone": "UTC"}

        monkeypatch.setattr(personal, "my_due_tasks", no_date)
        _freeze(monkeypatch, LATER_TODAY + timedelta(minutes=1))
        rows = {i["id"]: i for i in run(member(*ALL))["items"]}
        assert rows["tasks:t-soon"]["kind"] == "due_today"
        _freeze(monkeypatch, fakes.tomorrow + timedelta(minutes=1))
        rows = {i["id"]: i for i in run(member(*ALL))["items"]}
        assert rows["tasks:t-soon"]["kind"] == "overdue"

    def test_the_route_reads_no_clock_but_now(self):
        # A second ``datetime.now`` in the module would escape the freeze,
        # and the flake would come back.
        source = inspect.getsource(shell)
        for clock in ("datetime.now(", "datetime.utcnow(", "date.today(", "time.time("):
            assert source.count(clock) == (1 if clock == "datetime.now(" else 0), clock
        assert "return datetime.now(UTC)" in inspect.getsource(shell._now)


class TestTheCaps:
    def test_one_bounded_task_read_and_the_oldest_overdue_first(self, fakes):
        # 40 overdue tasks, more than the cap. The newest-created is the
        # oldest deadline, the case the old paged read lost.
        fakes.tasks[ME] = [_task(f"t-{n:03}", f"Task {n}", NOW - timedelta(hours=n + 1))
                           for n in range(40)]
        answer = run(member(*ALL), limit=50)
        tasks = [i for i in answer["items"] if i["app"] == "tasks"]
        assert len(tasks) == shell.PER_APP == 15
        assert tasks[0]["id"] == "tasks:t-039"
        calls = [kw for name, _, kw in fakes.calls if name == "my_due_tasks"]
        assert len(calls) == 1 and calls[0]["limit"] == shell.PER_APP
        assert {i["app"] for i in answer["items"]} == {"tasks", "projects", "email"}

    def test_each_mailbox_is_asked_for_the_cap_and_the_longest_wait_comes_first(self, fakes):
        fakes.threads["a-mine"] = [
            _thread(f"th-{n:02}", f"m-{n:02}", "s", NOW - timedelta(hours=n)) for n in range(30)]
        mail = [i for i in run(member(*ALL), limit=50)["items"] if i["app"] == "email"]
        assert len(mail) == 15
        assert mail[0]["id"] == "email:a-mine:th-29"
        asked = [kw["limit"] for name, _, kw in fakes.calls if name == "needs_reply_threads"]
        assert asked == [shell.PER_APP]

    def test_the_approvals_are_capped_and_the_longest_wait_comes_first(self, fakes):
        fakes.pending[ORG] = [
            {"id": f"pa-{n:02}", "actor": "agent:x", "action": "crm.zoho_update",
             "target": "t", "payload": {}, "status": "pending",
             "created_at": NOW - timedelta(minutes=n)} for n in range(30)]
        got = run(admin("approvals"), limit=50)["items"]
        assert len(got) == shell.PER_APP
        assert got[0]["id"] == "approvals:pa-29"

    def _flood(self, fakes, overdue: int, due_today: int) -> None:
        fakes.tasks[ME] = (
            [_task(f"t-o{n:02}", "x", NOW - timedelta(days=n + 1)) for n in range(overdue)]
            + [_task(f"t-d{n:02}", "x", LATER_TODAY) for n in range(due_today)])
        fakes.pending[ORG] = [
            {"id": f"pa-{n:02}", "actor": "agent:x", "action": "crm.zoho_update",
             "target": "t", "payload": {}, "status": "pending",
             "created_at": NOW - timedelta(minutes=n)} for n in range(15)]

    def test_approvals_never_push_out_the_members_own_work(self, fakes):
        # 15 overdue tasks and 15 approvals fill a limit of 30 by kind order
        # alone. The notifications and the replies must still arrive.
        self._flood(fakes, overdue=15, due_today=0)
        answer = run(admin(*ALL, "approvals"), limit=30)
        apps = [i["app"] for i in answer["items"]]
        assert apps.count("tasks") == 15
        assert apps.count("projects") == 2 and apps.count("email") == 2
        assert apps.count("approvals") == 11
        assert answer["count"] == 30

    def test_approvals_never_push_out_a_task_due_today(self, fakes):
        # Approvals sort before due today. At a limit of 25, the old cut gave
        # 10 overdue and 15 approvals, and no due-today row.
        self._flood(fakes, overdue=10, due_today=5)
        got = run(admin(*ALL, "approvals"), limit=25)["items"]
        assert len([i for i in got if i["kind"] == "due_today"]) == 5
        assert len([i for i in got if i["kind"] == "approval"]) == 25 - 19
        # The display order is unchanged: approvals still sit after overdue.
        kinds = [i["kind"] for i in got]
        assert kinds.index("approval") < kinds.index("due_today")

    def test_the_limit_defaults_to_30_and_stops_at_50(self, fakes):
        fakes.tasks[ME] = [_task(f"t-{n}", "x", NOW - timedelta(hours=n + 1))
                           for n in range(20)]
        fakes.notes[ME] = [dict(fakes.notes[ME][0], id=f"n-{n}") for n in range(20)]
        fakes.threads["a-mine"] = [
            _thread(f"th-{n}", f"m-{n}", "s", NOW - timedelta(hours=n)) for n in range(20)]
        assert run(member(*ALL))["count"] == 30
        assert run(member(*ALL), limit=500)["count"] == 45
        assert run(member(*ALL), limit=2)["count"] == 2
        assert run(member(*ALL), limit=0)["count"] == 1

    def test_total_counts_each_sources_capped_rows_before_the_cut(self, fakes):
        # NS-6: the bell's badge reads ``total``. 20 rows from each source,
        # capped at 15 each, are 45 before the feed's cut. ``count`` stays the
        # rows sent, as before.
        fakes.tasks[ME] = [_task(f"t-{n}", "x", NOW - timedelta(hours=n + 1))
                           for n in range(20)]
        fakes.notes[ME] = [dict(fakes.notes[ME][0], id=f"n-{n}") for n in range(20)]
        fakes.threads["a-mine"] = [
            _thread(f"th-{n}", f"m-{n}", "s", NOW - timedelta(hours=n)) for n in range(20)]
        answer = run(member(*ALL))
        assert answer["count"] == len(answer["items"]) == 30
        assert answer["total"] == 3 * shell.PER_APP == 45
        assert run(member(*ALL), limit=2)["total"] == 45
        assert run(member(*ALL), limit=500)["count"] == run(member(*ALL), limit=500)["total"] == 45

    def test_totals_count_each_answering_sources_rows_before_the_cut(self, fakes):
        # The sidebar's row counts read ``totals``. The replies sort last, so
        # the cut to 30 drops every one of them from ``items``, and a count
        # taken from ``items`` would say Email has nothing.
        fakes.tasks[ME] = [_task(f"t-{n}", "x", NOW - timedelta(hours=n + 1))
                           for n in range(20)]
        fakes.notes[ME] = [dict(fakes.notes[ME][0], id=f"n-{n}") for n in range(20)]
        fakes.threads["a-mine"] = [
            _thread(f"th-{n}", f"m-{n}", "s", NOW - timedelta(hours=n)) for n in range(20)]
        answer = run(member(*ALL))
        assert "email" not in {i["app"] for i in answer["items"]}
        # Projects is the bell's own unread count, and Email the digest's own
        # count. The lens read has no count, so Tasks is a floor (capped).
        assert answer["totals"] == {"tasks": 15, "projects": 20, "email": 20}
        assert answer["capped"] == ["tasks"]

    def test_a_short_read_is_exact_and_not_capped(self, fakes):
        answer = run(admin(*ALL, "approvals"))
        assert answer["capped"] == []
        assert answer["totals"]["email"] == 2
        # A mailbox below the cap runs no count: its rows are the number.
        assert "needs_reply_count" not in {name for name, _, _ in fakes.calls}

    def test_projects_total_is_the_bells_unread_count(self, fakes):
        fakes.notes[ME] = [dict(fakes.notes[ME][0], id=f"n-{n}") for n in range(40)]
        answer = run(member("projects"))
        assert len([i for i in answer["items"] if i["app"] == "projects"]) == shell.PER_APP
        assert answer["totals"]["projects"] == 40
        assert "projects" not in answer["capped"]

    def test_a_full_read_with_no_count_is_a_floor(self, fakes):
        fakes.tasks[ME] = [_task(f"t-{n}", "x", NOW - timedelta(hours=n + 1))
                           for n in range(19)]
        fakes.pending[ORG] = [dict(fakes.pending[ORG][0], id=f"pa-{n}",
                                   created_at=NOW - timedelta(minutes=n)) for n in range(20)]
        answer = run(admin(*ALL, "approvals"))
        assert answer["totals"]["tasks"] == shell.PER_APP
        assert answer["totals"]["approvals"] == shell.PER_APP
        assert set(answer["capped"]) == {"tasks", "approvals"}

    def test_a_full_mailbox_reads_the_digest_count(self, fakes):
        fakes.threads["a-mine"] = [
            _thread(f"th-{n}", f"m-{n}", "s", NOW - timedelta(hours=n)) for n in range(17)]
        answer = run(member("email"))
        assert answer["totals"]["email"] == 17
        assert "email" not in answer["capped"]
        asked = [kw["account_id"] for name, _, kw in fakes.calls if name == "needs_reply_count"]
        assert asked == ["a-mine"]

    def test_a_mailbox_count_that_fails_makes_email_a_floor(self, fakes):
        fakes.threads["a-mine"] = [
            _thread(f"th-{n}", f"m-{n}", "s", NOW - timedelta(hours=n)) for n in range(17)]
        fakes.fail["needs_reply_count"] = RuntimeError("db down")
        answer = run(member("email"))
        assert answer["sources"]["email"] == "ok"
        assert answer["totals"]["email"] == shell.PER_APP
        assert answer["capped"] == ["email"]

    def test_the_email_read_runs_no_unread_count(self, fakes):
        run(member("email"))
        called = {name for name, _, _ in fakes.calls}
        assert "feed_mailboxes" in called
        assert "list_accounts" not in called

    def test_totals_leave_out_a_failed_and_an_absent_source(self, fakes):
        fakes.fail["list_notifications"] = RuntimeError("db down")
        answer = run(member("email", "projects"))
        assert answer["sources"]["projects"] == "failed"
        assert answer["sources"]["approvals"] == "absent"
        assert set(answer["totals"]) == {"tasks", "email"}
        assert "projects" not in answer["capped"]


class TestAFailingAppIsLeftOut:
    @pytest.mark.parametrize(
        ("broken", "source"),
        [("my_due_tasks", "tasks"), ("list_notifications", "projects"),
         ("needs_reply_threads", "email"), ("feed_mailboxes", "email"),
         ("read_pending", "approvals")],
    )
    @pytest.mark.parametrize("error", [HTTPException(status_code=404, detail="gone"),
                                       RuntimeError("db down")])
    def test_its_source_reads_failed_and_the_rest_answer(self, fakes, broken, source, error):
        fakes.fail[broken] = error
        answer = run(admin(*ALL, "approvals"))
        assert answer["sources"][source] == "failed"
        assert source not in {i["app"] for i in answer["items"]}
        others = {k for k in ("tasks", "approvals", "projects", "email") if k != source}
        assert {answer["sources"][k] for k in others} == {"ok"}
        assert {i["app"] for i in answer["items"]} == others

    def test_one_failing_mailbox_costs_only_its_own_rows(self, fakes):
        fakes.accounts[ME].append({"id": "a-broken", "in_all_inboxes": True})
        fakes.fail_mailbox["a-broken"] = RuntimeError("provider down")
        answer = run(member(*ALL))
        assert answer["sources"]["email"] == "ok"
        assert "email:a-mine:th-old" in ids(answer)
        # The broken mailbox's replies are not counted, so the number is a
        # floor, and the row must say "N+" and never an exact-looking count.
        assert "email" in answer["capped"]

    def test_one_slow_mailbox_costs_only_its_own_rows(self, fakes, monkeypatch):
        monkeypatch.setattr(shell, "MAILBOX_TIMEOUT_S", 0.05)
        fakes.accounts[ME].insert(0, {"id": "a-slow", "in_all_inboxes": True})
        fakes.slow_mailbox.add("a-slow")
        answer = run(member(*ALL))
        assert answer["sources"]["email"] == "ok"
        assert "email:a-mine:th-old" in ids(answer)

    def test_every_mailbox_failing_reads_failed(self, fakes):
        fakes.fail_mailbox["a-mine"] = RuntimeError("provider down")
        answer = run(member(*ALL))
        assert answer["sources"]["email"] == "failed"

    def test_a_slow_app_is_left_out(self, fakes, monkeypatch):
        monkeypatch.setattr(shell, "PROVIDER_TIMEOUT_S", 0.001)
        answer = run(admin(*ALL, "approvals"))
        assert answer["items"] == []
        # `reminders` is absent while CALENDAR_REMINDERS is off (RM-2b).
        assert answer["sources"].pop("reminders") == "absent"
        # J2b-4a: `studio` is absent for a member without `studio:publish`.
        assert answer["sources"].pop("studio") == "absent"
        # AO-2: `providers` is absent for a member without `feature:chat`.
        assert answer["sources"].pop("providers") == "absent"
        # I8b-1b: `integrations` is absent for a member without the feature.
        assert answer["sources"].pop("integrations") == "absent"
        # E9c-1: `studio_timers` is absent for a member without `feature:studio`.
        assert answer["sources"].pop("studio_timers") == "absent"
        # I10a-2b: `studio_connections` is absent for a member without `feature:studio`.
        assert answer["sources"].pop("studio_connections") == "absent"
        # CSY-12: `mcp_health` is absent without `integrations:manage`.
        assert answer["sources"].pop("mcp_health") == "absent"
        # WA-C4b: `whatsapp_numbers` is absent while WHATSAPP_REAUTH_ORGS is off.
        assert answer["sources"].pop("whatsapp_numbers") == "absent"
        # WN-6: `whatsapp_invite` is absent for a member without `feature:chat`.
        assert answer["sources"].pop("whatsapp_invite") == "absent"
        # OB-16a: the two own-account sources are absent while OWN_RECONNECT_ORGS is off.
        assert answer["sources"].pop("own_mailboxes") == "absent"
        assert answer["sources"].pop("own_calendars") == "absent"
        assert answer["sources"].pop("own_agents") == "absent"
        # CRM-FORMS S8: `crm_forms` is absent for a member without `feature:crm`.
        assert answer["sources"].pop("crm_forms") == "absent"
        assert set(answer["sources"].values()) == {"failed"}

    def test_one_deadline_for_all_apps(self, fakes, monkeypatch):
        monkeypatch.setattr(shell, "TOTAL_BUDGET_S", 0.0)
        answer = run(admin(*ALL, "approvals"))
        assert answer["sources"].pop("studio") == "absent"
        assert answer["sources"].pop("providers") == "absent"
        assert answer["sources"].pop("integrations") == "absent"
        assert answer["sources"].pop("studio_timers") == "absent"
        assert answer["sources"].pop("studio_connections") == "absent"
        assert answer["sources"].pop("mcp_health") == "absent"
        # WA-C4b: `whatsapp_numbers` is absent while WHATSAPP_REAUTH_ORGS is off.
        assert answer["sources"].pop("whatsapp_numbers") == "absent"
        # WN-6: `whatsapp_invite` is absent for a member without `feature:chat`.
        assert answer["sources"].pop("whatsapp_invite") == "absent"
        assert answer["sources"].pop("crm_forms") == "absent"
        # OB-16a: this member holds no `feature:tasks`. They hold `feature:email`, and no
        # run starts here, so `own_mailboxes` reads `failed`, as `email` does, and
        # `own_agents` (EA-20b) reads `failed`, as `projects` does.
        assert answer["sources"].pop("own_calendars") == "absent"
        assert set(answer["sources"].values()) == {"failed"}
        assert fakes.calls == []

    def test_the_providers_never_overlap(self, fakes):
        run(member(*ALL))
        assert fakes.max_active == 1


# The REAL signatures, read at import time, before any fixture swaps them.


class TestTheCallsStayInStep:
    def test_the_lens_read_takes_the_member_and_a_limit(self):
        params = inspect.signature(_real_my_due_tasks).parameters
        assert list(params) == ["user", "limit"]
        assert params["limit"].kind is inspect.Parameter.KEYWORD_ONLY

    def test_the_approvals_read_takes_no_member_and_no_org(self):
        # The broker reads `current_tenant()` (H-201). An org passed in would
        # be one taken from somewhere other than the auth dependency.
        from action_broker.broker import read_pending

        assert list(inspect.signature(read_pending).parameters) == ["limit"]
        assert "_bound_tenant(" in inspect.getsource(read_pending)

    def test_the_feed_reads_the_bounded_queue_oldest_first(self, fakes):
        run(admin("approvals"))
        call = next(kw for n, _, kw in fakes.calls if n == "read_pending")
        assert "ORDER BY created_at ASC, id LIMIT :limit" in call["sql"]
        assert call["limit"] == shell.PER_APP

    def test_the_email_read_takes_the_member_a_mailbox_and_a_limit(self):
        assert list(inspect.signature(_real_needs_reply_threads).parameters) == [
            "user", "account_id", "limit"]

    def test_every_parameter_of_the_notification_route_is_named(self, fakes):
        run(member(*ALL))
        passed = set(next(kw for n, _, kw in fakes.calls if n == "list_notifications"))
        assert passed == set(inspect.signature(_real_list_notifications).parameters)


# ── The two app reads, by their SQL (R8 runs them for real) ─────────────────


class _RecordingDB:
    """Answers every statement with one row and no rows, and keeps the SQL.
    ``zone`` is the member's stored zone, ``user_settings.timezone``."""

    def __init__(self, zone: str = "UTC") -> None:
        self.sql: list[str] = []
        self.params: list[dict] = []
        self.zone = zone

    async def execute(self, stmt, params=None):
        self.sql.append(" ".join(str(stmt).split()))
        self.params.append(dict(params or {}))
        return SimpleNamespace(fetchone=lambda: SimpleNamespace(
            organization_id="org-1", timezone=self.zone), fetchall=list, scalar=lambda: 0)


def _recording(monkeypatch, module, zone: str = "UTC") -> _RecordingDB:
    db = _RecordingDB(zone)

    @asynccontextmanager
    async def _session(*_a, **_k):
        yield db

    monkeypatch.setattr(module, "_tenant_session", _session)
    return db


class TestTheLensRead:
    def test_it_is_one_bounded_read_of_the_lens_oldest_deadline_first(self, monkeypatch):
        db = _recording(monkeypatch, personal)
        asyncio.run(personal.my_due_tasks(member("projects"), limit=15))
        reads = [s for s in db.sql if "FROM pm_tasks t" in s]
        assert len(reads) == 1, "one query per load, whatever the list's size"
        sql = reads[0]
        # The lens's own membership fragment, never a second visibility rule.
        assert " ".join(personal.MY_TASKS_FROM.split()) in sql
        assert " ".join(personal.DEFERRED_CLAUSE.split()) in sql
        assert personal.DUE_BY_TODAY_CLAUSE in sql
        assert personal.ACTIONABLE_CLAUSE in sql
        assert sql.endswith("ORDER BY t.due_at ASC, t.id LIMIT :limit")
        bind = db.params[db.sql.index(sql)]
        assert bind["limit"] == 15 and bind["who"] == ME

    def test_the_bound_is_the_start_of_the_members_tomorrow(self, monkeypatch):
        db = _recording(monkeypatch, personal)
        answer = asyncio.run(personal.my_due_tasks(member("projects"), limit=15))
        bind = next(p for s, p in zip(db.sql, db.params, strict=True) if "FROM pm_tasks t" in s)
        today = datetime.fromisoformat(answer["today"]).date()
        assert bind["due_before"] == datetime.combine(
            today + timedelta(days=1), datetime.min.time(), tzinfo=bind["due_before"].tzinfo)
        assert bind["due_before"].utcoffset() is not None

    def test_the_bound_is_the_members_tomorrow_not_utcs(self, monkeypatch):
        # 11:30 UTC on 9 October is 01:30 on 10 October on Kiritimati (+14).
        # The member's today is the 10th, and their tomorrow starts at 10:00
        # UTC on the 10th. UTC would say the 9th, and a bound of midnight.
        frozen = datetime(2026, 10, 9, 11, 30, tzinfo=UTC)

        class _Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return frozen if tz is None else frozen.astimezone(tz)

        monkeypatch.setattr(personal, "datetime", _Clock)
        db = _recording(monkeypatch, personal, zone="Pacific/Kiritimati")
        answer = asyncio.run(personal.my_due_tasks(member("projects"), limit=15))
        bind = next(p for s, p in zip(db.sql, db.params, strict=True) if "FROM pm_tasks t" in s)
        assert answer["timezone"] == "Pacific/Kiritimati"
        assert answer["today"] == "2026-10-10"
        assert str(bind["today"]) == "2026-10-10", "the deferral clause uses the member's date"
        assert bind["due_before"] == datetime(2026, 10, 10, 10, 0, tzinfo=UTC)
        # 23:59 on the member's 10th is due today, and is in. 00:01 on the
        # member's 11th is due tomorrow, and is out.
        due_today = datetime(2026, 10, 10, 9, 59, tzinfo=UTC)
        due_tomorrow = datetime(2026, 10, 10, 10, 1, tzinfo=UTC)
        assert due_today < bind["due_before"] <= due_tomorrow

    def test_the_sql_leaves_out_what_the_python_rule_calls_not_mine_to_act_on(self):
        clause = personal.ACTIONABLE_CLAUSE
        assert "'SOMEDAY'" in clause and "'TRASH'" in clause
        for disposition in personal.NOT_NOW_DISPOSITIONS:
            assert f"p.disposition IS DISTINCT FROM '{disposition}'" in clause
        assert {"DONE", "TRASH", "SOMEDAY", "REFERENCE"} == personal.NOT_DUE_WORK
        assert "s.category = 'backlog'" in clause
        for category in personal.CLOSING_CATEGORIES:
            assert f"'{category}'" in clause


class TestTheEmailRead:
    def test_it_reads_the_digests_live_threads_oldest_first_with_a_limit(self, monkeypatch):
        db = _recording(monkeypatch, digest)
        asyncio.run(digest.needs_reply_threads(member("email"), "a-1", 15))
        owner = db.sql[0]
        assert "FROM email_accounts WHERE id = :id AND user_id = :uid" in owner
        assert db.params[0] == {"id": "a-1", "uid": ME}
        threads = next(s for s in db.sql if "FROM email_thread_status ts" in s)
        assert " ".join(digest._LIVE_THREAD.split()) in threads
        assert "ts.status = 'NEEDS_REPLY'" in threads
        assert "ORDER BY ts.last_message_at ASC LIMIT :lim" in threads
        assert db.params[db.sql.index(threads)]["lim"] == 15

    def test_the_live_rule_leaves_out_snoozed_trash_junk_and_archive(self):
        rule = " ".join(digest._LIVE_THREAD.split())
        assert "tem.snoozed_until > now()" in rule
        # Archive is "dealt with", the rule Reply Zero applies to its active
        # buckets, so an archived thread never asks for a reply.
        assert "IN ('trash', 'junk', 'archive')" in rule

    def test_another_members_mailbox_is_404_before_any_thread_read(self, monkeypatch):
        db = _recording(monkeypatch, digest)

        async def no_row(stmt, params=None):
            db.sql.append(str(stmt))
            return SimpleNamespace(fetchone=lambda: None, fetchall=list)

        db.execute = no_row
        with pytest.raises(HTTPException) as e:
            asyncio.run(digest.needs_reply_threads(member("email"), "a-theirs", 15))
        assert e.value.status_code == 404
        assert not [s for s in db.sql if "email_thread_status" in s]


class TestTheRouteIsMounted:
    def test_the_gateway_serves_shell_needs(self, monkeypatch):
        # `main.py` mounts every router inside `try/except: pass`, so an import
        # error would hide the route. This finds it.
        monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")
        from fastapi.routing import iter_route_contexts
        from gateway.main import app

        paths = {getattr(c, "path", None) for c in iter_route_contexts(app.routes)}
        assert "/shell/needs" in paths
        assert "/shell/search" in paths  # non-vacuity: the walk sees the router


class TestAnAgentQuestionReadsAsTheProjectsBellReadsIt:
    """WS-55 EA-12c fix round 1: the shell bell names an outside agent's
    client as the Projects UI does ("Claude Code"), with the same verb."""

    def test_the_sentence_names_the_client(self):
        row = {"kind": "agent_question", "actor": "mcp:claude.ai:claude-code",
               "task_title": "Fix the extruder", "task_number": 12}
        assert shell._sentence(row) == "Claude Code asked you about #12 Fix the extruder"

    def test_the_name_is_the_one_label_of_the_case_file(self):
        """WS-55 EA-13a. The bell reads ``agent_oauth.client_label``, the ONE
        label map. ``tests/fixtures/agent_client_names.json`` holds each case,
        and ``agentRuns.test.ts`` reads the same file. Mutation: a second
        table in ``needs.py`` that titles a slug fails here."""
        import json
        from pathlib import Path

        cases = json.loads((Path(__file__).resolve().parents[1] / "fixtures"
                            / "agent_client_names.json").read_text(encoding="utf-8"))
        for case in cases["cases"]:
            assert shell.client_name(case["via"]) == case["label"], case["why"]
        assert not hasattr(shell, "CLIENT_NAMES")

    def test_the_verb_is_the_one_of_notifications_ts(self):
        import re
        from pathlib import Path

        src = (Path(__file__).resolve().parents[2] / "workbench" / "control_plane" / "src"
               / "app" / "projects" / "lib" / "notifications.ts").read_text(encoding="utf-8")
        verb = re.search(r'agent_question:\s*"([^"]+)"', src)
        assert verb is not None and verb.group(1) == shell._VERB["agent_question"]


class TestTheReminderSource:
    """WS-66 RM-2b: the reminders are ONE needs source, for the bell and My
    Day. The flag is read inside the provider (``SourceAbsent`` when off)."""

    @staticmethod
    def _row(rid: str, *, state: str = "due", step: str = "fired") -> dict:
        return {"id": rid, "title": f"Call {rid}", "kind": "action", "state": state,
                "step": step, "step_at": NOW, "fire_at": NOW - timedelta(minutes=5),
                "cycles": 0}

    def _on(self, monkeypatch, rows: list[dict]) -> None:
        import gateway.routes.projects.reminders as rem

        async def my_open_cards(user, *, now, limit):
            return rows[:limit], None

        monkeypatch.setattr(rem, "reminders_enabled", lambda: True)
        monkeypatch.setattr(rem, "my_open_cards", my_open_cards)

    def test_a_due_reminder_is_one_calendar_row_with_its_link(self, fakes, monkeypatch):
        self._on(monkeypatch, [self._row("r-1")])
        answer = run(member("projects"))
        [row] = [i for i in answer["items"] if i["app"] == "calendar"]
        assert row["kind"] == "reminder_due"
        assert row["href"] == "/chat?do=new-chat&reminder=r-1"
        assert row["id"] == "reminders:r-1"
        assert answer["sources"]["reminders"] == "ok"
        assert answer["totals"]["reminders"] == 1

    def test_the_state_and_the_step_choose_the_kind(self, fakes, monkeypatch):
        self._on(monkeypatch, [self._row("r-1"),
                               self._row("r-2", step="check_back"),
                               self._row("r-3", state="unconfirmed", step="gave_up")])
        answer = run(member("projects"))
        kinds = {i["id"]: i["kind"] for i in answer["items"] if i["app"] == "calendar"}
        assert kinds == {"reminders:r-1": "reminder_due",
                         "reminders:r-2": "reminder_check",
                         "reminders:r-3": "reminder_unconfirmed"}

    def test_no_open_card_gives_no_row_but_an_ok_source(self, fakes, monkeypatch):
        self._on(monkeypatch, [])
        answer = run(member("projects"))
        assert not [i for i in answer["items"] if i["app"] == "calendar"]
        assert answer["sources"]["reminders"] == "ok"

    def test_with_the_flag_off_the_source_is_absent_and_reads_nothing(
        self, fakes, monkeypatch,
    ):
        import gateway.routes.projects.reminders as rem

        async def boom(*a, **k):
            raise AssertionError("the store was read with the flag off")

        monkeypatch.setattr(rem, "reminders_enabled", lambda: False)
        monkeypatch.setattr(rem, "my_open_cards", boom)
        answer = run(member("projects"))
        assert answer["sources"]["reminders"] == "absent"
        assert not [i for i in answer["items"] if i["app"] == "calendar"]

    def test_a_member_without_projects_gets_no_reminder(self, fakes, monkeypatch):
        self._on(monkeypatch, [self._row("r-1")])
        answer = run(member("email"))
        assert answer["sources"]["reminders"] == "absent"
        assert not [i for i in answer["items"] if i["app"] == "calendar"]

    def test_the_source_is_ungated_and_registers_before_approvals(self):
        provider = shell.REGISTRY["reminders"]
        assert provider.needs is True and provider.gated is False
        assert provider.features == ("projects",)
        order = [p.source for p in shell.needs_providers()]
        assert order[-1] == "approvals"
        assert order.index("reminders") == order.index("approvals") - 1

    def test_the_fired_kinds_come_first_and_the_unconfirmed_last(self):
        """RX-7. Mutation: put `reminder_due` back after `needs_reply` in
        `KIND_ORDER` and this fails, and so does the cut test below."""
        order = [k for k, _ in sorted(shell.KIND_ORDER.items(), key=lambda kv: kv[1])]
        assert order[:2] == ["reminder_due", "reminder_check"]
        assert order[-1] == "reminder_unconfirmed"
        assert all(shell.NEWEST_FIRST[k] is False for k in shell.REMINDER_KINDS)

    def test_the_cut_keeps_a_fired_reminder_behind_thirty_other_rows(self):
        """RX-7. The server keeps the first `size` rows. Thirty overdue tasks
        and one fired reminder: the reminder stays."""
        at = "2026-11-02T08:00:00+00:00"
        rows = [{"id": f"tasks:{n}", "kind": "overdue", "app": "projects", "at": at}
                for n in range(30)]
        rows.append({"id": "reminders:r-1", "kind": "reminder_due", "app": "calendar", "at": at})
        rows.append({"id": "reminders:r-2", "kind": "reminder_check", "app": "calendar", "at": at})
        cut = shell._fit(rows, shell.DEFAULT_LIMIT)
        ids = [i["id"] for i in cut["items"]]
        assert ids[:2] == ["reminders:r-1", "reminders:r-2"]
        assert cut["count"] == shell.DEFAULT_LIMIT and cut["total"] == 32


class TestTheStudioApprovalSource:
    """WS-STU J2b-4a: a share that waits for approval is ONE needs source for
    a holder of `studio:publish`. It reuses the kind `approval` with app
    `studio`, calls the route's own list, and drops the member's own rows."""

    RIGHT = "studio:publish"

    @staticmethod
    def _holder(email: str = ME) -> UserContext:
        return UserContext(
            email=email, role=UserRole.EMPLOYEE, organization_id=ORG,
            access=EffectiveAccess(role_granted=frozenset(
                {"feature:studio", "studio:publish"})))

    @staticmethod
    def _row(pid: str, version: int, *, owner: str = OTHER, published_by: str | None = None,
             asked_by: str | None = None) -> dict:
        return {"package_id": pid, "name": f"App {pid}", "owner_email": owner,
                "version": version, "published_by": published_by or owner,
                "published_at": NOW.isoformat(), "requested_by": asked_by or owner,
                "requested_at": (NOW - timedelta(minutes=version)).isoformat(),
                "manifest": {"studio": 1, "secret": "SECRET-MANIFEST"},
                "manifest_hash": "h"}

    def _on(self, monkeypatch, rows: list[dict], *, studio: bool = True,
            host: bool = True, truncated: bool = False,
            skills: list[dict] | None = None, skills_truncated: bool = False,
            run_as: list[dict] | None = None, run_as_truncated: bool = False,
            run_as_flag: bool = True) -> list:
        """The three route lists as fakes. *calls* records each read: the app
        list as ``(email, state)``, the skill list (J2d) as ``("skills",
        email, state)``, the run-as list (STU-B6c-3b) as ``("run_as",
        email)``."""
        from gateway.package_host import flags as host_flags
        from gateway.routes.studio import flags as studio_flags
        from gateway.routes.studio import packages
        from gateway.routes.studio import skills as skill_routes

        calls: list = []

        async def list_approvals(user, state):
            calls.append((user.email, state))
            return {"state": "pending", "approvals": rows, "truncated": truncated}

        async def list_skill_shares(user, state):
            calls.append(("skills", user.email, state))
            return {"state": "pending", "shares": list(skills or []),
                    "truncated": skills_truncated}

        async def read_run_as_named(user, *, pending_only=False):
            # Review item a: the source asks for pending rows only.
            assert pending_only is True
            calls.append(("run_as", user.email))
            return {"items": list(run_as or []), "truncated": run_as_truncated}

        monkeypatch.setattr(studio_flags, "studio_allowed", lambda org: studio)
        monkeypatch.setattr(host_flags, "package_host_allowed", lambda org: host)
        monkeypatch.setattr(studio_flags, "run_as_consent_allowed", lambda org: run_as_flag)
        monkeypatch.setattr(packages, "list_approvals", list_approvals)
        monkeypatch.setattr(skill_routes, "list_skill_shares", list_skill_shares)
        monkeypatch.setattr(packages, "read_run_as_named", read_run_as_named)
        return calls

    @staticmethod
    def _mine(answer: dict) -> list[dict]:
        return [i for i in answer["items"] if i["app"] == "studio"]

    def test_a_holder_gets_one_row_for_each_pending_version(self, fakes, monkeypatch):
        calls = self._on(monkeypatch, [self._row("p1", 1), self._row("p1", 2),
                                       self._row("p2", 1)])
        answer = run(self._holder())
        rows = self._mine(answer)
        assert sorted(r["id"] for r in rows) == [
            "studio-approval:p1:1", "studio-approval:p1:2", "studio-approval:p2:1"]
        assert {(r["id"], r["kind"], r["href"], r["act"], r["act_ref"]) for r in rows} == {
            (f"studio-approval:{p}:{v}", "approval", f"/studio/approvals?pkg={p}&v={v}", None, None)
            for p, v in (("p1", 1), ("p1", 2), ("p2", 1))}
        # J2b-4b: the row opens the approvals screen on its version.
        assert shell.STUDIO_HREF == "/studio/approvals"
        assert answer["sources"]["studio"] == "ok"
        assert answer["totals"]["studio"] == 3
        assert calls and calls[0][1] is None
        # J2d: the skill list is read too, with the same explicit state.
        assert ("skills", ME, None) in calls

    def test_the_row_names_the_app_the_version_and_who_asked_and_no_manifest(
        self, fakes, monkeypatch,
    ):
        self._on(monkeypatch, [self._row("p1", 3, asked_by="priya@customer.example")])
        [row] = self._mine(run(self._holder()))
        assert row["title"] == "A share waits for your approval"
        assert row["detail"] == "App p1, version 3. Asked by priya."
        assert "SECRET-MANIFEST" not in repr(row) and "manifest" not in row

    def test_a_member_without_the_right_gets_no_approval_and_the_lists_never_run(
        self, fakes, monkeypatch,
    ):
        """STU-B6c-3b: the source runs for each member of Studio, for the
        run-as rows. The app and skill lists still need ``studio:publish``.
        Mutation: drop the ``publisher`` check -> the app list runs -> red."""
        calls = self._on(monkeypatch, [self._row("p1", 1)], skills=[self._skill("s1", 1)])
        user = member("studio")
        answer = run(user)
        assert answer["sources"]["studio"] == "ok"
        assert not self._mine(answer)
        assert calls == [("run_as", ME)]

    def test_with_no_right_and_the_host_off_the_source_is_absent(self, fakes, monkeypatch):
        """STU-B6c-3b: no row of the source can reach this member, so the
        answer is the answer of before. Mutation: drop the ``SourceAbsent``
        of that case -> the source reads ``ok`` -> red."""
        calls = self._on(monkeypatch, [self._row("p1", 1)], host=False)
        answer = run(member("studio"))
        assert answer["sources"]["studio"] == "absent"
        assert calls == []

    def test_with_studio_off_the_source_is_absent_and_no_route_runs(
        self, fakes, monkeypatch,
    ):
        calls = self._on(monkeypatch, [self._row("p1", 1)], studio=False,
                         skills=[self._skill("s1", 1)])
        answer = run(self._holder())
        assert answer["sources"]["studio"] == "absent"
        assert not self._mine(answer)
        assert calls == []

    def test_with_the_host_off_only_the_app_rows_leave(self, fakes, monkeypatch):
        """WS-STU J2d: a skill share needs no install (J2c), so
        ``PACKAGE_HOST_ORGS`` gates the app rows only. Mutation: read the host
        flag before the skill rows -> the skill row leaves -> red."""
        calls = self._on(monkeypatch, [self._row("p1", 1)], host=False,
                         skills=[self._skill("s1", 1)])
        answer = run(self._holder())
        assert answer["sources"]["studio"] == "ok"
        assert [r["id"] for r in self._mine(answer)] == ["studio-skill-share:s1:1"]
        assert calls == [("skills", ME, None)]

    def test_the_members_own_rows_are_dropped_case_and_space_blind(
        self, fakes, monkeypatch,
    ):
        self._on(monkeypatch, [
            self._row("own", 1, owner=ME.upper()),
            self._row("pub", 1, owner=OTHER, published_by=f" {ME} "),
            self._row("theirs", 1)])
        rows = self._mine(run(self._holder()))
        assert [r["id"] for r in rows] == ["studio-approval:theirs:1"]

    def test_a_truncated_list_marks_the_source_capped(self, fakes, monkeypatch):
        self._on(monkeypatch, [self._row("p1", 1)], truncated=True)
        answer = run(self._holder())
        assert "studio" in answer["capped"]

    # -- WS-STU J2d: a skill share that waits for a holder --

    @staticmethod
    def _skill(sid: str, version: int, *, owner: str = OTHER,
               asked_by: str | None = None) -> dict:
        return {"skill_id": sid, "name": f"Skill {sid}", "slug": sid,
                "description": "SECRET-DESCRIPTION", "owner_email": owner,
                "version": version, "requested_by": asked_by or owner,
                "requested_at": (NOW - timedelta(minutes=version)).isoformat(),
                "body": {"instructions": "SECRET-BODY"}, "content_hash": "c" * 64}

    def test_a_holder_gets_one_row_for_each_skill_ask_of_another_member(
        self, fakes, monkeypatch,
    ):
        """J2d: one row for each pending skill ask. The row holds the name,
        the version and who asked, no body and no hash, and no act. It opens
        a new chat with the ask drafted, and the words hold ids only.
        Mutation: drop the owner check -> the member's own ask shows -> red."""
        sid = str(uuid.uuid4())
        self._on(monkeypatch, [], skills=[
            self._skill(sid, 2, asked_by="priya@customer.example"),
            self._skill("own", 1, owner=f" {ME.upper()} ")])
        answer = run(self._holder())
        [row] = self._mine(answer)
        assert row["id"] == f"studio-skill-share:{sid}:2"
        assert (row["kind"], row["app"], row["act"], row["act_ref"]) == (
            "approval", "studio", None, None)
        assert row["title"] == "A skill share waits for your approval"
        assert row["detail"] == f"Skill {sid}, version 2. Asked by priya."
        assert row["href"] == shell.skill_share_href(sid, 2)
        for secret in ("SECRET-BODY", "SECRET-DESCRIPTION", "c" * 64):
            assert secret not in repr(row)
        href = urlsplit(row["href"])
        assert href.path == "/chat"
        query = parse_qs(href.query)
        assert query["do"] == ["new-chat"]
        [words] = query["q"]
        assert words == (f"Review the skill share ask of skill {sid}, version 2: "
                         "approve or reject.")
        # TOF-4b fence: the words name an act, and hold the ids and nothing else.
        assert "approve" in words and "reject" in words
        assert re.sub(r"[A-Za-z]+", "", words.replace(sid, "")).strip(" .:,-") == "2"
        for secret in ("Skill ", "priya", "SECRET"):
            assert secret not in words
        # The words load the share pack by its words, and no other Studio pack.
        from acb_skills import tool_packs as tp
        assert tp.matched_layer("studio-share", words) == "words"
        assert tp.matched_layer("studio", words) is None

    def test_a_cut_skill_list_marks_the_source_capped(self, fakes, monkeypatch):
        self._on(monkeypatch, [], skills=[self._skill("s1", 1)], skills_truncated=True)
        answer = run(self._holder())
        assert "studio" in answer["capped"]

    def test_a_member_without_the_right_reads_no_skill_list(self, fakes, monkeypatch):
        calls = self._on(monkeypatch, [], skills=[self._skill("s1", 1)])
        answer = run(member("studio"))
        assert not self._mine(answer)
        assert ("skills", ME, None) not in calls

    # -- STU-B6c-3b: an install that another person named the member to run as --

    @staticmethod
    def _wait(pid: str, scope: str = "org", *, set_by: str | None = OTHER,
              run_as: str = ME, consented: bool = False) -> dict:
        return {"package_id": pid, "scope": scope, "run_as": run_as, "set_by": set_by,
                "set_at": NOW.isoformat(), "consented": consented}

    def test_a_plain_member_gets_one_row_for_each_wait_of_another_person(
        self, fakes, monkeypatch,
    ):
        """STU-B6c-3b. A member with no ``studio:publish`` gets the row. It
        links to the package preview, with the scope of a group install.
        Mutation: put ``permission=STUDIO_APPROVAL_RIGHT`` back on the
        registry -> the source reads ``absent`` -> red."""
        self._on(monkeypatch, [], run_as=[
            self._wait("p1"), self._wait("p2", "group:ops", set_by="priya@customer.example")])
        answer = run(member("studio"))
        rows = sorted(self._mine(answer), key=lambda r: r["id"])
        assert [(r["id"], r["kind"], r["href"], r["act"]) for r in rows] == [
            ("studio-run-as:p1:org", "approval", "/studio/package-preview?pkg=p1", None),
            ("studio-run-as:p2:group:ops", "approval",
             "/studio/package-preview?pkg=p2&scope=group%3Aops", None)]
        assert rows[0]["title"] == "An app waits for your consent to run as you"
        assert rows[1]["detail"] == "Named by priya."
        assert answer["totals"]["studio"] == 2

    def test_a_self_named_or_consented_install_gives_no_row(self, fakes, monkeypatch):
        """STU-B6c-3b. Mutation: drop the ``_same_person`` check -> the
        self-named row shows -> red. Drop the ``consented`` check -> the
        consented row shows -> red. Drop the ``declined`` check -> the
        declined row shows -> red."""
        self._on(monkeypatch, [], run_as=[
            self._wait("self", set_by=f" {ME.upper()} "),
            self._wait("done", consented=True),
            {**self._wait("no"), "declined": True},
            self._wait("none", set_by=None),
            self._wait("wait")])
        rows = self._mine(run(member("studio")))
        assert [r["id"] for r in rows] == ["studio-run-as:wait:org"]

    def test_with_the_host_off_a_holder_reads_no_run_as_list(self, fakes, monkeypatch):
        """STU-B6c-3b: ``PACKAGE_HOST_ORGS`` gates the run-as rows, as it
        gates the route. Mutation: read the run-as list with the host off
        -> red."""
        calls = self._on(monkeypatch, [], host=False, run_as=[self._wait("p1")])
        answer = run(self._holder())
        assert ("run_as", ME) not in calls
        assert not self._mine(answer)

    def test_with_the_run_as_flag_off_a_plain_member_reads_absent(self, fakes, monkeypatch):
        """STU-B6c-3b repair: ``STUDIO_RUN_AS_CONSENT_ORGS`` off gives the
        answer of before the slice. No run-as list runs, so Reach and the feed
        send no row. Mutation: drop the flag from ``run_as`` in
        ``_studio_approvals`` -> the list runs and the source reads ``ok``
        -> red."""
        calls = self._on(monkeypatch, [], run_as=[self._wait("p1")], run_as_flag=False)
        answer = run(member("studio"))
        assert answer["sources"]["studio"] == "absent"
        assert calls == []
        holder = self._on(monkeypatch, [], run_as=[self._wait("p1")], run_as_flag=False)
        assert not self._mine(run(self._holder()))
        assert ("run_as", ME) not in holder

    def test_a_cut_run_as_list_marks_the_source_capped(self, fakes, monkeypatch):
        self._on(monkeypatch, [], run_as=[self._wait("p1")], run_as_truncated=True)
        assert "studio" in run(member("studio"))["capped"]

    def test_the_source_registers_before_the_reminders_and_approvals_stays_last(self):
        provider = shell.REGISTRY["studio"]
        assert (provider.needs, provider.gated, provider.admin) == (True, False, False)
        # STU-B6c-3b: the right chooses rows inside the run, and gates no source.
        assert provider.permission is None and provider.hash_permission == self.RIGHT
        assert provider.kinds == {"approval"}
        order = [p.source for p in shell.needs_providers()]
        assert order[-1] == "approvals"
        assert order.index("studio") < order.index("reminders")


class TestTheApiConnectionBell:
    """FLOW-6 (task 5245, integrations_console.md §3.11.5): one item for each
    API connection that reads ``reconnect`` or ``more_access``, for a holder
    of ``integrations:manage``. The R8 twin is ``test_flow6_*`` in
    ``test_api_connect_r8.py``.

    Mutations, each killed here: drop either flag gate (the flag test), put a
    date in the item (the repeat test), take the state out of the id (the
    new-state test), take the Studio flags for this part (the first test)."""

    @staticmethod
    def _holder(*, manage: bool = True) -> UserContext:
        right = {"integrations:manage"} if manage else set()
        return UserContext(
            email=ME, role=UserRole.EMPLOYEE, organization_id=ORG,
            access=EffectiveAccess(role_granted=frozenset({"feature:integrations"} | right)))

    @staticmethod
    def _on(monkeypatch, rows: list, *, apis: str = "*", reconnect: str = "*") -> list:
        from acb_common import get_settings
        from gateway.routes import api_connections

        calls: list = []

        async def attention_rows(org: str) -> list:
            calls.append(org)
            return list(rows)

        monkeypatch.setattr(get_settings(), "api_connections_orgs", apis, raising=False)
        monkeypatch.setattr(get_settings(), "api_reconnect_orgs", reconnect, raising=False)
        monkeypatch.setattr(api_connections, "attention_rows", attention_rows)
        return calls

    @staticmethod
    def _row(name: str, label: str, state: str, *reasons: str) -> object:
        from gateway.routes.api_connections import AttentionRow

        return AttentionRow(name, label, state, reasons)

    @staticmethod
    def _mine(answer: dict) -> list[dict]:
        return [i for i in answer["items"] if i["kind"] == "connection_attention"]

    def test_one_item_for_each_connection_with_its_need_and_the_deep_link(
            self, fakes, monkeypatch):
        calls = self._on(monkeypatch, [
            self._row("acme_erp", "acme_erp", "reconnect", "connection_error"),
            self._row("salesforce", "Salesforce", "reconnect", "token_refused"),
            self._row("zoho_books", "Zoho Books", "more_access", "missing_scope")])
        answer = run(self._holder())
        assert answer["sources"]["integrations"] == "ok"
        assert answer["totals"]["integrations"] == 3
        assert [(r["id"], r["title"], r["detail"], r["href"]) for r in self._mine(answer)] == [
            ("integrations:api:acme_erp:reconnect", "Connect acme_erp again",
             "It does not work now.", "/integrations?view=connections"),
            ("integrations:api:salesforce:reconnect", "Connect Salesforce again",
             "It needs a new sign-in.", "/integrations?view=apis&connect=salesforce"),
            ("integrations:api:zoho_books:more_access", "Give Zoho Books more access",
             "Some of its actions need more access.",
             "/integrations?view=apis&connect=zoho_books")]
        assert calls == [ORG]

    def test_the_same_state_gives_the_same_item_and_a_new_state_replaces_it(
            self, fakes, monkeypatch):
        self._on(monkeypatch, [self._row("zoho_books", "Zoho Books", "reconnect",
                                         "token_refused")])
        [first], [second] = self._mine(run(self._holder())), self._mine(run(self._holder()))
        assert first == second and first["at"] is None
        self._on(monkeypatch, [self._row("zoho_books", "Zoho Books", "more_access",
                                         "missing_scope")])
        [other] = self._mine(run(self._holder()))
        assert other["id"] != first["id"]
        self._on(monkeypatch, [])
        assert self._mine(run(self._holder())) == []

    def test_a_member_without_the_right_gets_no_item_and_no_read(self, fakes, monkeypatch):
        calls = self._on(monkeypatch, [self._row("zoho_books", "Zoho Books", "reconnect")])
        assert self._mine(run(self._holder(manage=False))) == [] and calls == []

    @pytest.mark.parametrize("off", ["apis", "reconnect"])
    def test_with_a_flag_off_there_is_no_item_and_no_read(self, fakes, monkeypatch, off):
        calls = self._on(monkeypatch, [self._row("zoho_books", "Zoho Books", "reconnect")],
                         **{off: ""})
        answer = run(self._holder())
        assert answer["sources"]["integrations"] == "absent" and calls == []

    def test_the_words_are_of_the_state_of_the_title(self, fakes, monkeypatch):
        """A failed row that also lacks a scope reads "does not work", and not
        "need more access" under the title "Connect again"."""
        self._on(monkeypatch, [self._row("zoho_books", "Zoho Books", "reconnect",
                                         "connection_error", "missing_scope")])
        [item] = self._mine(run(self._holder()))
        assert (item["title"], item["detail"]) == (
            "Connect Zoho Books again", "It does not work now.")

    def test_every_reason_of_the_two_states_has_words(self):
        """A new reason code needs a sentence, or it reads "does not work"."""
        from gateway.connections.api import connect
        from gateway.routes.shell import needs as shell

        asks = {r for r, s in connect._STATE_OF.items()
                if s in (connect.ATTENTION_RECONNECT, connect.ATTENTION_MORE_ACCESS)}
        assert asks - set(shell._API_NEED) == {"template_unavailable", "connection_error"}


class TestOnePartOfTheIntegrationsBellFails:
    """FLOW-6b (task 7255): a part that raises leaves the rows of the others.

    Mutations, each killed here: catch nothing (the first test), give an empty
    ``ok`` when no row is left (the second), drop ``broke`` from ``capped`` (the
    first), put the text of the error in the log (the first)."""

    PARTS: ClassVar[dict[str, str]] = {
        "asks": "_connection_asks", "links": "_link_attention", "apis": "_api_attention"}

    @classmethod
    def _parts(cls, monkeypatch, **found: object) -> None:
        for part, name in cls.PARTS.items():
            value = found[part]

            async def read(user, value=value):
                if isinstance(value, Exception):
                    raise value
                return value

            monkeypatch.setattr(shell, name, read)

    @staticmethod
    def _item(part: str) -> dict:
        return shell._item(id=f"integrations:{part}:x", app="integrations",
                           kind="connection_attention", title=part, detail="d",
                           href="/integrations", at=None)

    def _found(self, part: str, *, rows: bool = True) -> object:
        items = [self._item(part)] if rows else []
        return shell.Found(items, len(items), capped=False) if part == "asks" else items

    @pytest.mark.parametrize("bad", ["asks", "links", "apis"])
    def test_the_rows_of_the_other_two_parts_stay(self, fakes, monkeypatch, caplog, bad):
        self._parts(monkeypatch, **{p: RuntimeError("secret text") if p == bad
                                    else self._found(p) for p in self.PARTS})
        answer = run(TestTheApiConnectionBell._holder())
        mine = {i["id"] for i in answer["items"] if i["app"] == "integrations"}
        assert mine == {f"integrations:{p}:x" for p in self.PARTS if p != bad}
        assert answer["sources"]["integrations"] == "ok"
        assert answer["totals"]["integrations"] == 2
        assert "integrations" in answer["capped"], "the count is a floor"
        [line] = [r.getMessage() for r in caplog.records if "part failed" in r.getMessage()]
        assert f"part={bad} error=RuntimeError" in line and "secret" not in line

    @pytest.mark.parametrize("bad", ["asks", "links", "apis"])
    @pytest.mark.parametrize("rest", ["empty", "dark"])
    def test_no_row_left_reads_failed_and_never_an_empty_ok(self, fakes, monkeypatch, bad, rest):
        def other(part: str) -> object:
            if rest == "empty":
                return self._found(part, rows=False)
            return shell.SourceAbsent("dark") if part == "asks" else None

        self._parts(monkeypatch, **{p: RuntimeError("x") if p == bad else other(p)
                                    for p in self.PARTS})
        answer = run(TestTheApiConnectionBell._holder())
        assert answer["sources"]["integrations"] == "failed"

    def test_three_parts_with_no_row_and_no_error_read_ok(self, fakes, monkeypatch):
        self._parts(monkeypatch, **{p: self._found(p, rows=False) for p in self.PARTS})
        answer = run(TestTheApiConnectionBell._holder())
        assert answer["sources"]["integrations"] == "ok"
        assert "integrations" not in answer["capped"]


class TestTheConnectionAskSource:
    """WS-STU I8b-1b (``ai_studio.md`` §8.2): the open asks of the org are ONE
    needs source for a holder of ``integrations:manage``. It gives one row for
    each provider with the count of the askers, names no member, and rides
    ``STUDIO_ORGS`` and ``STUDIO_CONNECTION_GATE_ORGS``. The R8 twin is
    ``TestTheConnectionAskSource`` in ``test_shell_needs_r8.py``.

    Mutations, each killed here: drop either flag gate (the flag tests), drop
    ``permission`` (the member test), put an email in the row (the no-name
    test), one row for each asker (the grouping test)."""

    RIGHT = "integrations:manage"

    @staticmethod
    def _holder(email: str = ME, org: str = ORG) -> UserContext:
        return UserContext(
            email=email, role=UserRole.EMPLOYEE, organization_id=org,
            access=EffectiveAccess(role_granted=frozenset(
                {"feature:integrations", "integrations:manage"})))

    @staticmethod
    def _ask(provider: str, member_email: str, minutes: int) -> object:
        from gateway.connections.attention import OpenAsk

        return OpenAsk(provider=provider, member_email=member_email, package_id="pkg-1",
                       asked_at=NOW - timedelta(minutes=minutes))

    def _on(self, monkeypatch, asks: list, *, studio: bool = True, gate: bool = True) -> list:
        """The one reader as a fake. *calls* records the org of each read."""
        from acb_common import studio_flags as gate_flags
        from gateway.connections import attention
        from gateway.routes.studio import flags as studio_flags

        calls: list = []

        async def open_asks(org, *, limit=attention.OPEN_ASKS_LIMIT):
            calls.append(org)
            return list(asks)

        monkeypatch.setattr(studio_flags, "studio_allowed", lambda org: studio)
        monkeypatch.setattr(gate_flags, "connection_gate_on", lambda org: gate)
        monkeypatch.setattr(attention, "open_asks", open_asks)
        return calls

    @staticmethod
    def _mine(answer: dict) -> list[dict]:
        return [i for i in answer["items"] if i["app"] == "integrations"]

    def test_a_holder_gets_one_row_for_each_provider_with_a_count(self, fakes, monkeypatch):
        calls = self._on(monkeypatch, [
            self._ask("mcp:tally", "ann@customer.example", 5),
            self._ask("mcp:tally", "bob@customer.example", 30),
            self._ask("hubspot", "ann@customer.example", 10)])
        answer = run(self._holder())
        rows = self._mine(answer)
        assert answer["sources"]["integrations"] == "ok"
        assert answer["totals"]["integrations"] == 2
        # The oldest ask first, and `at` is the oldest ask of the provider.
        assert [r["id"] for r in rows] == ["integrations:ask:mcp:tally",
                                           "integrations:ask:hubspot"]
        tally, hub = rows
        assert (tally["kind"], tally["act"], tally["act_ref"]) == ("connection_ask", None, None)
        assert tally["at"] == (NOW - timedelta(minutes=30)).isoformat()
        assert tally["detail"] == "2 members asked for this connection."
        assert hub["detail"] == "1 member asked for this connection."
        assert tally["title"] == "Connect the MCP server tally"
        assert tally["href"] == "/integrations?add=mcp&name=tally"
        from gateway.routes.integrations_connections import setup_href_for
        assert hub["href"] == setup_href_for("hubspot")
        # The org comes from the session.
        assert calls == [ORG]

    def test_the_row_names_no_member(self, fakes, monkeypatch):
        self._on(monkeypatch, [self._ask("mcp:tally", "ann.secret@customer.example", 5)])
        [row] = self._mine(run(self._holder()))
        assert "ann" not in repr(row).lower()
        assert "@" not in repr(row)

    def test_a_member_without_the_right_gets_absent_and_no_read(self, fakes, monkeypatch):
        calls = self._on(monkeypatch, [self._ask("mcp:tally", OTHER, 5)])
        user = UserContext(email=ME, role=UserRole.EMPLOYEE, organization_id=ORG,
                           access=EffectiveAccess(role_granted=frozenset(
                               {"feature:integrations", "feature:studio"})))
        answer = run(user)
        assert answer["sources"]["integrations"] == "absent"
        assert not self._mine(answer)
        assert calls == []

    @pytest.mark.parametrize("off", ["studio", "gate"])
    def test_with_either_flag_off_the_source_is_absent_and_no_read(
        self, fakes, monkeypatch, off,
    ):
        calls = self._on(monkeypatch, [self._ask("mcp:tally", OTHER, 5)],
                         studio=off != "studio", gate=off != "gate")
        answer = run(self._holder())
        assert answer["sources"]["integrations"] == "absent"
        assert not self._mine(answer)
        assert calls == []

    def test_no_ask_gives_no_row_and_reads_ok(self, fakes, monkeypatch):
        self._on(monkeypatch, [])
        answer = run(self._holder())
        assert answer["sources"]["integrations"] == "ok"
        assert not self._mine(answer)

    def test_the_rows_stop_at_per_app_and_the_source_is_capped(self, fakes, monkeypatch):
        asks = [self._ask(f"mcp:srv{n:02d}", OTHER, n) for n in range(shell.PER_APP + 3)]
        self._on(monkeypatch, asks)
        answer = run(self._holder(), limit=shell.MAX_LIMIT)
        assert len(self._mine(answer)) == shell.PER_APP
        assert "integrations" in answer["capped"]

    def test_a_full_read_marks_the_source_capped(self, fakes, monkeypatch):
        from gateway.connections import attention

        asks = [self._ask("mcp:tally", f"m{n}@customer.example", n)
                for n in range(attention.OPEN_ASKS_LIMIT)]
        self._on(monkeypatch, asks)
        answer = run(self._holder())
        assert [r["detail"] for r in self._mine(answer)] == [
            f"{attention.OPEN_ASKS_LIMIT} members asked for this connection."]
        assert "integrations" in answer["capped"]

    def test_an_ask_yields_to_the_members_own_work(self):
        assert "connection_ask" in shell.YIELDING_KINDS
        order = [k for k, _ in sorted(shell.KIND_ORDER.items(), key=lambda kv: kv[1])]
        assert order.index("connection_ask") == order.index("approval") + 1
        assert shell.NEWEST_FIRST["connection_ask"] is False

    def test_the_source_registers_after_email_and_before_studio(self):
        provider = shell.REGISTRY["integrations"]
        assert (provider.needs, provider.gated, provider.admin) == (True, False, False)
        assert provider.features == ("integrations",)
        assert provider.permission == self.RIGHT
        # LCJ-5: the same source gives the link rows that need an admin.
        assert provider.kinds == {"connection_ask", "connection_attention"}
        order = [p.source for p in shell.needs_providers()]
        assert order.index("integrations") == order.index("email") + 1
        # WS-STU I10a-2b: `studio_connections` sits between the asks and `studio`.
        assert order.index("integrations") == order.index("studio_connections") - 1
        # CSY-12: `mcp_health` sits between `studio_connections` and `studio`.
        assert order.index("studio_connections") == order.index("mcp_health") - 1
        # WA-C4b: `whatsapp_numbers` sits right after `mcp_health`.
        assert order.index("mcp_health") == order.index("whatsapp_numbers") - 1
        # OB-16a: the member's own accounts sit between `whatsapp_numbers` and `studio`.
        assert order[order.index("whatsapp_numbers") + 1:order.index("studio")] == [
            "whatsapp_invite",  # WN-6
            "own_mailboxes", "own_calendars", "own_agents"]
        assert order[-1] == "approvals"


class TestTheConnectionBrokenSource:
    """WS-STU I10a-2b (``ai_studio_rows/I10a.md``, "The decisions of
    I10a-2b"): an open ``broken`` row of the org is ONE needs source,
    ``studio_connections``, kind ``connection_broken``, app ``integrations``.
    The member who connected an org row of the provider gets the row, and so
    does each owner of an app that a live org install names. Nobody else does.
    The R8 twin is ``TestTheConnectionBrokenSource`` in ``test_shell_needs_r8.py``.

    The fake session runs the three statements of the source by their text.
    It applies a filter only while the text of the statement holds it. So a
    statement that drops ``scope_kind = 'org'`` or the published-version rule
    gives a row to the wrong member, and a test here fails.

    Mutations, each killed here: drop either flag gate (the flag tests), drop
    the org filter of ``store.broken_by`` (the member-row test), drop
    ``ORG_LIVE_FILTER_SQL`` from ``OWNERS_NAMING_SQL`` (the draft and private
    tests), give the row to each member (the other-member test), read the
    audience with no break (the no-break test)."""

    ORG_ID = "5b0c6a1e-2f44-4c1d-9a55-3b7f00a1c0de"
    OWNER = "owner@customer.example"
    PROVIDER = "mcp:tally"

    def _user(self, email: str = ME, features: frozenset[str] | None = None) -> UserContext:
        return UserContext(
            email=email, role=UserRole.EMPLOYEE, organization_id=self.ORG_ID,
            access=EffectiveAccess(role_granted=features or frozenset({"feature:studio"})))

    def _on(self, monkeypatch, *, breaks=None, conns=None, installs=None,
            studio: bool = True, gate: bool = True) -> list:
        """The two flags, and one fake session for the three statements. The
        list that comes back holds ``("session", org)`` for each session and
        ``("sql", <which>)`` for each statement."""
        from collections import namedtuple

        from acb_common import studio_flags as gate_flags
        from gateway.connections import attention, store
        from gateway.package_host import resolve
        from gateway.routes.studio import flags as studio_flags

        breaks = [(self.PROVIDER, NOW - timedelta(minutes=40))] if breaks is None else breaks
        conns = [] if conns is None else conns
        installs = [] if installs is None else installs
        log: list = []
        brk = namedtuple("brk", "provider asked_at")

        class _Result:
            def __init__(self, rows):
                self._rows = rows

            def all(self):
                return list(self._rows)

        class _DB:
            async def execute(self, clause, params=None):
                sql, params = str(clause.text), dict(params or {})
                if sql == attention._OPEN_BREAKS_SQL:
                    log.append(("sql", "open_breaks"))
                    assert params["org"] == TestTheConnectionBrokenSource.ORG_ID
                    return _Result([brk(p, at) for p, at in breaks])
                if sql == store._BROKEN_BY_SQL:
                    log.append(("sql", "broken_by"))
                    rows = [c for c in conns if c["provider"] in params["providers"]]
                    if "scope_kind = 'org'" in sql:
                        rows = [c for c in rows if c["scope"] == "org"]
                    if "status <> 'connected'" in sql:
                        rows = [c for c in rows if c["status"] != "connected"]
                    return _Result([(c["provider"], c["by"]) for c in rows])
                if sql == resolve.OWNERS_NAMING_SQL:
                    log.append(("sql", "owners_naming"))
                    rows = list(installs)
                    if "package_install.scope_kind = 'org'" in sql:
                        rows = [i for i in rows if i["scope"] == "org"]
                    if "package_install.version IS NOT NULL" in sql:
                        rows = [i for i in rows if i["version"] is not None]
                    return _Result([({"connections": i["names"]}, i["owner"].lower())
                                    for i in rows])
                raise AssertionError(f"an unknown statement: {sql[:80]}")

        @asynccontextmanager
        async def session(org):
            log.append(("session", org))
            yield _DB()

        monkeypatch.setattr(studio_flags, "studio_allowed", lambda org: studio)
        monkeypatch.setattr(gate_flags, "connection_gate_on", lambda org: gate)
        monkeypatch.setattr(attention, "tenant_session", session)
        return log

    def _conn(self, by: str | None, *, scope: str = "org", status: str = "needs_reconnect") -> dict:
        return {"provider": self.PROVIDER, "scope": scope, "status": status, "by": by}

    def _install(self, owner: str, *, scope: str = "org", version: int | None = 1) -> dict:
        return {"owner": owner, "scope": scope, "version": version, "names": [self.PROVIDER]}

    def _mine(self, answer: dict) -> list[dict]:
        return [i for i in answer["items"] if i["kind"] == "connection_broken"]

    def _go(self, email: str = ME) -> dict:
        return run(self._user(email), org=self.ORG_ID)

    @pytest.mark.parametrize("off", ["studio", "gate"])
    def test_with_either_flag_off_the_source_is_absent_and_sends_no_sql(
        self, fakes, monkeypatch, off,
    ):
        log = self._on(monkeypatch, conns=[self._conn(ME)],
                       installs=[self._install(self.OWNER)],
                       studio=off != "studio", gate=off != "gate")
        answer = self._go()
        assert answer["sources"]["studio_connections"] == "absent"
        assert "studio_connections" not in answer["totals"]
        assert not self._mine(answer)
        assert log == []

    def test_the_connection_owner_gets_one_row(self, fakes, monkeypatch):
        from gateway.routes.integrations_connections import setup_href_for

        log = self._on(monkeypatch, conns=[self._conn(ME)])
        answer = self._go()
        assert answer["sources"]["studio_connections"] == "ok"
        assert answer["totals"]["studio_connections"] == 1
        [row] = self._mine(answer)
        assert row == {
            "id": "studio_connections:broken:mcp:tally", "app": "integrations",
            "kind": "connection_broken", "title": "Reconnect the MCP server tally",
            "detail": "An app needs this connection, and it stopped working.",
            "href": setup_href_for(self.PROVIDER),
            "at": (NOW - timedelta(minutes=40)).isoformat(), "act": None, "act_ref": None}
        # ONE session reads the breaks, and ONE more reads the audience.
        assert [e for e in log if e[0] == "session"] == [("session", self.ORG_ID)] * 2
        assert [e[1] for e in log if e[0] == "sql"] == ["open_breaks", "broken_by",
                                                        "owners_naming"]

    def test_each_app_owner_gets_one_row(self, fakes, monkeypatch):
        self._on(monkeypatch, conns=[self._conn(OTHER)],
                 installs=[self._install(self.OWNER), self._install("Two@Customer.Example")])
        for email in (self.OWNER, "two@customer.example"):
            assert [r["id"] for r in self._mine(self._go(email))] == [
                "studio_connections:broken:mcp:tally"], email

    def test_any_other_member_gets_no_row(self, fakes, monkeypatch):
        self._on(monkeypatch, conns=[self._conn(OTHER)], installs=[self._install(self.OWNER)])
        answer = self._go(ME)
        assert answer["sources"]["studio_connections"] == "ok"
        assert not self._mine(answer)

    def test_after_a_delete_only_the_app_owners_get_the_row(self, fakes, monkeypatch):
        self._on(monkeypatch, conns=[], installs=[self._install(self.OWNER)])
        assert not self._mine(self._go(ME))
        assert len(self._mine(self._go(self.OWNER))) == 1

    def test_a_member_row_gives_its_member_no_row(self, fakes, monkeypatch):
        self._on(monkeypatch, conns=[self._conn(ME, scope="member")])
        assert not self._mine(self._go(ME))

    def test_a_connected_org_row_gives_no_row(self, fakes, monkeypatch):
        self._on(monkeypatch, conns=[self._conn(ME, status="connected")])
        assert not self._mine(self._go(ME))

    @pytest.mark.parametrize("install", [{"scope": "org", "version": None},
                                         {"scope": "private", "version": 1},
                                         {"scope": "group", "version": 1}])
    def test_a_draft_or_a_private_install_gives_its_owner_no_row(
        self, fakes, monkeypatch, install,
    ):
        self._on(monkeypatch, installs=[self._install(self.OWNER, **install)])
        assert not self._mine(self._go(self.OWNER))

    def test_the_member_compare_folds_case_and_spaces_and_skips_a_sentinel(
        self, fakes, monkeypatch,
    ):
        self._on(monkeypatch, conns=[self._conn("  Member@Customer.EXAMPLE "),
                                     self._conn(None), self._conn("migrated-from-provider-keys")])
        assert len(self._mine(self._go(ME))) == 1
        self._on(monkeypatch, conns=[self._conn(None), self._conn("migrated-from-provider-keys")])
        assert not self._mine(self._go("migrated-from-provider-keys"))

    def test_no_break_stops_the_source_after_one_read(self, fakes, monkeypatch):
        log = self._on(monkeypatch, breaks=[], conns=[self._conn(ME)])
        answer = self._go()
        assert answer["sources"]["studio_connections"] == "ok"
        assert not self._mine(answer)
        assert log == [("session", self.ORG_ID), ("sql", "open_breaks")]

    def test_the_row_names_no_member_and_no_app(self, fakes, monkeypatch):
        self._on(monkeypatch, conns=[self._conn(ME)], installs=[self._install(self.OWNER)])
        [row] = self._mine(self._go(ME))
        assert "@" not in repr(row)
        assert "owner" not in repr(row).lower()

    def test_a_member_without_the_feature_gets_absent_and_no_sql(self, fakes, monkeypatch):
        log = self._on(monkeypatch, conns=[self._conn(ME)])
        user = self._user(features=frozenset({"feature:projects"}))
        answer = run(user, org=self.ORG_ID)
        assert answer["sources"]["studio_connections"] == "absent"
        assert log == []

    def test_the_kind_sorts_after_the_asks_oldest_first_and_does_not_yield(self):
        order = [k for k, _ in sorted(shell.KIND_ORDER.items(), key=lambda kv: kv[1])]
        assert shell.KIND_ORDER["connection_broken"] == 7
        assert order.index("connection_broken") == order.index("connection_ask") + 1
        assert shell.NEWEST_FIRST["connection_broken"] is False
        assert "connection_broken" not in shell.YIELDING_KINDS

    def test_the_source_registers_right_after_integrations(self):
        provider = shell.REGISTRY["studio_connections"]
        assert (provider.needs, provider.gated, provider.admin) == (True, False, False)
        assert provider.features == ("studio",)
        assert provider.permission is None
        assert provider.app == "integrations"
        assert provider.kinds == {"connection_broken"}
        order = [p.source for p in shell.needs_providers()]
        assert order.index("studio_connections") == order.index("integrations") + 1

    def test_one_filter_decides_a_live_org_install(self):
        from gateway.connections import store
        from gateway.package_host import resolve

        assert resolve.NAMED_IN_ORG_SQL.endswith(resolve.ORG_LIVE_FILTER_SQL)
        assert resolve.OWNERS_NAMING_SQL.endswith(resolve.ORG_LIVE_FILTER_SQL)
        assert resolve.INSTALL_LIVE_FROM_SQL in resolve.OWNERS_NAMING_SQL
        assert "scope_kind = 'org'" in store._BROKEN_BY_SQL


class TestTheTimerBell:
    """STU-E9c-1 (``ai_studio_rows/E9c.md``): the needs source
    ``studio_timers`` names each Studio record whose timer ends soon, with the
    kind ``timer_soon`` and the app ``studio``. ``STUDIO_TIMER_BELL_ORGS`` and
    ``STUDIO_ORGS`` gate it inside. The R8 twin is ``TestTheTimerBell`` in
    ``test_shell_needs_r8.py``, which holds the visibility rules.

    Mutations, each killed here: drop the flag gate (the flag tests), register
    the source in another place (the order test), drop the client line of the
    kind in ``needs.ts`` (the client test, the P1 class of the lost build)."""

    @staticmethod
    def _member(org: str | None = ORG) -> UserContext:
        return UserContext(
            email=ME, role=UserRole.EMPLOYEE, organization_id=org,
            access=EffectiveAccess(role_granted=frozenset({"feature:studio"})))

    @staticmethod
    def _on(monkeypatch, rows: list, *, studio: str = "*", bell: str = "*",
            capped: bool = False, edge: str | None = None) -> list:
        """The settings, and the read as a fake. *calls* records each read."""
        from acb_common import get_settings
        from gateway.studio import objects_store, timer_bell

        calls: list = []

        async def bell_rows(user, *, limit):
            calls.append((user.organization_id, user.email, limit))
            return objects_store.TimersSoon(tuple(rows), capped, edge)

        monkeypatch.setattr(get_settings(), "studio_orgs", studio)
        monkeypatch.setattr(get_settings(), "studio_timer_bell_orgs", bell)
        monkeypatch.setattr(timer_bell, "bell_rows", bell_rows)
        return calls

    @staticmethod
    def _row(rid: str, due: datetime, title: str = "Claim 7") -> object:
        from gateway.studio.objects_store import TimerSoon

        return TimerSoon(package_id="p-1", object_id="o-1", object_name="claim", rule="sla",
                         record_id=rid, due_at=due.isoformat(), title=title)

    @staticmethod
    def _mine(answer: dict) -> list[dict]:
        return [i for i in answer["items"] if i["kind"] == "timer_soon"]

    @pytest.mark.parametrize(("studio", "bell"), [("*", ""), ("", "*"), ("org-x", "*"),
                                                  ("*", "org-x")])
    def test_with_a_flag_off_the_source_is_absent_and_reads_nothing(
        self, monkeypatch, studio: str, bell: str,
    ):
        calls = self._on(monkeypatch, [self._row("r-1", NOW)], studio=studio, bell=bell)
        answer = run(self._member())
        assert answer["sources"]["studio_timers"] == "absent"
        assert "studio_timers" not in answer["totals"]
        assert self._mine(answer) == [] and answer["total"] == 0
        assert calls == []

    def test_a_member_without_the_feature_is_absent(self, monkeypatch):
        calls = self._on(monkeypatch, [self._row("r-1", NOW)])
        answer = run(member("projects"))
        assert answer["sources"]["studio_timers"] == "absent"
        assert calls == []

    def test_with_the_flag_on_each_row_is_a_timer_soon_row(self, monkeypatch):
        late, soon = NOW + timedelta(minutes=50), NOW + timedelta(minutes=5)
        edge = (NOW + timedelta(minutes=5)).isoformat()
        calls = self._on(monkeypatch, [self._row("r-2", late, "Claim 9"), self._row("r-1", soon)],
                         edge=edge)
        answer = run(self._member())
        assert calls == [(ORG, ME, shell.PER_APP)]
        assert answer["sources"]["studio_timers"] == "ok"
        assert answer["totals"]["studio_timers"] == 2
        rows = self._mine(answer)
        assert [r["id"] for r in rows] == ["studio-timer:p-1:claim:sla:r-1",
                                           "studio-timer:p-1:claim:sla:r-2"]
        first = rows[0]
        assert (first["app"], first["title"], first["act"], first["act_ref"]) == (
            "studio", "Claim 7", None, None)
        assert first["detail"] == "Its timer ends soon"
        assert first["href"] == "/studio/package-preview?pkg=p-1&ro=claim&rec=r-1"
        assert first["at"] == soon.isoformat()

    def test_the_provider_passes_the_next_edge_and_the_cap(self, monkeypatch):
        edge = (NOW + timedelta(minutes=7)).isoformat()
        self._on(monkeypatch, [self._row("r-1", NOW + timedelta(minutes=9))], capped=True,
                 edge=edge)
        found = asyncio.run(shell._studio_timers(self._member()))
        assert found.next_edge == edge
        assert found.capped is True
        assert found.signals is None

    def test_the_kind_comes_right_after_overdue_and_does_not_yield(self):
        order = [k for k, _ in sorted(shell.KIND_ORDER.items(), key=lambda kv: kv[1])]
        assert order.index("timer_soon") == order.index("overdue") + 1
        assert "timer_soon" not in shell.YIELDING_KINDS
        assert shell.NEWEST_FIRST["timer_soon"] is False

    def test_the_source_registers_after_studio_and_before_providers(self):
        provider = shell.REGISTRY["studio_timers"]
        assert (provider.needs, provider.gated, provider.admin) == (True, False, False)
        assert provider.features == ("studio",)
        assert provider.permission is None
        assert provider.kinds == {"timer_soon"} and provider.app == "studio"
        assert provider.handled is None
        order = [p.source for p in shell.needs_providers()]
        assert order.index("studio_timers") == order.index("studio") + 1
        # CRM-FORMS S8 put `crm_forms` between `studio_timers` and `providers`.
        assert order.index("studio_timers") < order.index("providers")

    def test_the_package_check_maps_the_owner_the_install_and_nothing(self):
        """Review P1: the owner reads the draft, an install reads its version,
        and any other answer reads nothing (fail closed)."""
        from acb_common.studio_rules import parse_rules
        from gateway.package_host.viewer import InstalledApp
        from gateway.studio import objects_store, packages_store, timer_bell

        app = InstalledApp(id="a", version=1, manifest={"objects": [
            {"name": "claim", "fields": [{"key": k} for k in ("due", "agent", "state")]},
            {"name": "slim", "fields": [{"key": k} for k in ("due", "agent")]},
        ]})
        def owned(status: str, paused_at: datetime | None = None) -> packages_store.Package:
            pkg = packages_store.Package.__new__(packages_store.Package)
            object.__setattr__(pkg, "status", status)
            object.__setattr__(pkg, "paused_at", paused_at)
            return pkg

        assert timer_bell.reach(owned("draft")) is objects_store.OWNER_READ
        assert timer_bell.reach(owned("live")) is objects_store.OWNER_READ
        # Task 6798: a paused and an archived app give their owner no row.
        assert timer_bell.reach(owned("live", datetime.now(UTC))) is None
        assert timer_bell.reach(owned("archived")) is None
        assert timer_bell.reach(app) is app
        for other in (None, True, "a", object()):
            assert timer_bell.reach(other) is None
        [rule] = parse_rules([{"name": "sla", "kind": "timer", "field": "due",
                               "pause": {"field": "state", "in": ["waiting"]},
                               "warn_before": 3600, "person": "agent"}])
        reach = objects_store._bell_reach
        assert reach(objects_store.OWNER_READ, "memo", rule) == (True, None)
        assert reach(app, "claim", rule) == (True, frozenset({"due", "agent", "state"}))
        assert reach(app, "memo", rule) == (False, None)
        assert reach(app, "slim", rule)[0] is False
        assert reach(None, "claim", rule) == (False, None)
        assert reach(True, "claim", rule) == (False, None)


class TestTheFormBell:
    """CRM-FORMS S8 (``crm_conversational.md`` "S8 build notes"): the needs
    source ``crm_forms`` names each lead, contact or deal that holds an open
    form task of the member, with the kind ``form_record`` and the app
    ``crm``. The forms flag and the CRM access rule gate it inside. The R8
    twin is ``tests/unit/test_crm_form_bell_r8.py``, which holds the real SQL.

    Mutations, each killed here: drop the flag gate or the access gate (the
    gate tests read no row and call no read), read ``failed`` for a 403 (the
    access test), drop the cap (the cap test), register the source in another
    place (the order test), drop the client line of the kind (the client test)."""

    @staticmethod
    def _member(*features: str, org: str | None = ORG) -> UserContext:
        return UserContext(
            email=ME, role=UserRole.EMPLOYEE, organization_id=org,
            access=EffectiveAccess(role_granted=frozenset(
                f"feature:{f}" for f in (features or ("crm",)))))

    @staticmethod
    def _on(monkeypatch, rows: list, *, crm: str = "*", forms: str = "*",
            refuse: int | None = None, notices: list | None = None,
            mail: str = "", waits: list | None = None, taken: list | None = None) -> dict:
        """The settings, the access rule and the read as fakes. The answer
        records each call of the access rule and of the read."""
        from acb_common import get_settings
        from gateway.routes.crm import access, activities, form_mail
        from gateway.routes.crm import forms as crm_forms

        calls: dict = {"access": [], "read": []}

        async def my_waiting_mails(user, *, limit):
            calls.setdefault("waits", []).append((user.organization_id, user.email, limit))
            return list(waits or [])

        monkeypatch.setattr(form_mail, "my_waiting_mails", my_waiting_mails)

        async def require_crm_access(user):
            calls["access"].append(user.email)
            if refuse is not None:
                raise HTTPException(status_code=refuse, detail="no")

        async def my_form_records(user, *, limit):
            calls["read"].append((user.organization_id, user.email, limit))
            return list(rows)

        async def my_form_notices(user, *, limit):
            calls.setdefault("notices", []).append((user.organization_id, user.email, limit))
            return list(notices or [])

        monkeypatch.setattr(crm_forms, "my_form_notices", my_form_notices)

        async def my_taken_down(user, *, limit):
            calls.setdefault("taken", []).append((user.organization_id, user.email, limit))
            return list(taken or [])

        monkeypatch.setattr(crm_forms, "my_taken_down", my_taken_down)
        settings = get_settings()
        monkeypatch.setattr(settings, "crm_enabled", bool(crm), raising=False)
        monkeypatch.setattr(settings, "crm_orgs", crm, raising=False)
        monkeypatch.setattr(settings, "crm_forms_orgs", forms, raising=False)
        monkeypatch.setattr(settings, "crm_forms_mail_orgs", mail, raising=False)
        monkeypatch.setattr(access, "require_crm_access", require_crm_access)
        monkeypatch.setattr(activities, "my_form_records", my_form_records)
        return calls

    @staticmethod
    def _row(kind: str, rid: str, at: datetime, subject: str = "New lead from Contact us",
             label: str | None = "Asha Rao") -> dict:
        return {"record_kind": kind, "record_id": rid, "label": label, "subject": subject,
                "created_at": at}

    @staticmethod
    def _mine(answer: dict) -> list[dict]:
        return [i for i in answer["items"] if i["kind"] == "form_record"]

    @staticmethod
    def _crm_admin() -> UserContext:
        return UserContext(
            email=ME, role=UserRole.EMPLOYEE, organization_id=ORG,
            access=EffectiveAccess(role_granted=frozenset({"feature:crm", "admin:access:manage"})))

    @staticmethod
    def _notice(**over) -> dict:
        return {"form_id": "f-1", "name": "Contact us", "day": "2026-12-07", "failed": 0,
                "failed_at": None, "full_today": False, "last_at": NOW, **over}

    def test_a_crm_admin_gets_the_form_notices(self, monkeypatch):
        calls = self._on(monkeypatch, [self._row("lead", "l-1", NOW)], notices=[
            self._notice(failed=1, failed_at=NOW - timedelta(hours=1)),
            self._notice(form_id="f-2", name="Quote", failed=3, failed_at=NOW, full_today=True),
        ])
        answer = run(self._crm_admin())
        assert calls["notices"] == [(ORG, ME, shell.PER_APP + 1)]
        rows = {r["id"]: r for r in self._mine(answer)}
        assert set(rows) == {"crm_forms:failed:f-1", "crm_forms:failed:f-2",
                             "crm_forms:full:f-2:2026-12-07", "crm_forms:lead:l-1"}
        one = rows["crm_forms:failed:f-1"]
        assert (one["title"], one["detail"], one["href"], one["act"]) == (
            "A form answer did not reach the CRM", "Contact us", "/crm?tab=forms&form=f-1", None)
        assert rows["crm_forms:failed:f-2"]["title"] == "3 form answers did not reach the CRM"
        assert rows["crm_forms:full:f-2:2026-12-07"]["title"] == "A form is full for today"
        assert answer["totals"]["crm_forms"] == 4

    # ── A form that our own staff closed (task 5900) ────────────────────────

    @staticmethod
    def _taken() -> list[dict]:
        return [{"form_id": "f-9", "name": "Launch", "reason": "It copies a bank", "at": NOW}]

    @pytest.mark.parametrize("state", [
        {}, {"forms": ""}, {"crm": ""}, {"refuse": 403}])
    def test_a_form_that_we_closed_shows_in_each_state(self, monkeypatch, state: dict):
        """The company must read it, also when it is off the forms flag. Mutation:
        read it after the flag -> red."""
        self._on(monkeypatch, [], taken=self._taken(), **state)
        answer = run(self._crm_admin())
        [row] = self._mine(answer)
        assert (row["id"], row["title"], row["detail"], row["href"]) == (
            "crm_forms:taken:f-9", "Metorite closed a web form", "Launch: It copies a bank",
            "/crm?tab=forms&form=f-9")
        assert answer["sources"]["crm_forms"] == "ok"

    def test_only_a_crm_admin_reads_it(self, monkeypatch):
        calls = self._on(monkeypatch, [], taken=self._taken())
        assert self._mine(run(self._member())) == [] and "taken" not in calls

    def test_it_never_hides_behind_the_other_notices(self, monkeypatch):
        self._on(monkeypatch, [], taken=self._taken(), notices=[
            self._notice(form_id=f"f-{n}", failed=1, failed_at=NOW) for n in range(shell.PER_APP)])
        assert "crm_forms:taken:f-9" in [r["id"] for r in self._mine(run(self._crm_admin()))]

    def test_it_does_not_make_the_other_rows_wait(self, monkeypatch):
        """Each read starts before the other one ends. Mutation: await the read
        of the closed forms alone -> red (its time limit drops the row)."""
        from gateway.routes.crm import activities
        from gateway.routes.crm import forms as crm_forms

        self._on(monkeypatch, [], taken=self._taken())
        taken_in, records_in = asyncio.Event(), asyncio.Event()

        async def my_taken_down(user, *, limit):
            taken_in.set()
            await records_in.wait()
            return self._taken()

        async def my_form_records(user, *, limit):
            records_in.set()
            await taken_in.wait()
            return []

        monkeypatch.setattr(crm_forms, "my_taken_down", my_taken_down)
        monkeypatch.setattr(activities, "my_form_records", my_form_records)
        assert [r["id"] for r in self._mine(run(self._crm_admin()))] == ["crm_forms:taken:f-9"]

    def test_a_fault_of_it_keeps_the_other_rows(self, monkeypatch, caplog):
        from gateway.routes.crm import forms as crm_forms

        self._on(monkeypatch, [self._row("lead", "l-1", NOW)])

        async def broken(user, *, limit):
            raise RuntimeError("asha@shop.test")

        monkeypatch.setattr(crm_forms, "my_taken_down", broken)
        assert [r["id"] for r in self._mine(run(self._crm_admin()))] == ["crm_forms:lead:l-1"]
        (line,) = [r for r in caplog.records if r.message == "shell.needs form takedowns failed"]
        assert line.error == "RuntimeError" and "asha" not in str(line.__dict__).lower()

    def test_a_member_who_is_no_crm_admin_reads_no_notice(self, monkeypatch):
        calls = self._on(monkeypatch, [], notices=[self._notice(failed=1, failed_at=NOW)])
        answer = run(self._member())
        assert self._mine(answer) == [] and "notices" not in calls

    def test_new_records_never_push_a_notice_out(self, monkeypatch):
        rows = [self._row("lead", f"l-{n:02d}", NOW - timedelta(minutes=n))
                for n in range(shell.PER_APP + 1)]
        self._on(monkeypatch, rows, notices=[
            self._notice(failed=1, failed_at=NOW - timedelta(days=3))])
        answer = run(self._crm_admin())
        assert "crm_forms:failed:f-1" in [r["id"] for r in self._mine(answer)]
        assert len(self._mine(answer)) == shell.PER_APP and "crm_forms" in answer["capped"]

    def test_a_failed_notice_read_keeps_the_record_rows(self, monkeypatch, caplog):
        from gateway.routes.crm import forms as crm_forms

        self._on(monkeypatch, [self._row("lead", "l-1", NOW)])

        async def broken(user, *, limit):
            raise RuntimeError("Asha asha@shop.test")

        monkeypatch.setattr(crm_forms, "my_form_notices", broken)
        answer = run(self._crm_admin())
        assert answer["sources"]["crm_forms"] == "ok"
        assert [r["id"] for r in self._mine(answer)] == ["crm_forms:lead:l-1"]
        (line,) = [r for r in caplog.records if r.message == "shell.needs form notices failed"]
        assert line.error == "RuntimeError" and "asha" not in str(line.__dict__).lower()

    def test_a_slow_notice_read_keeps_the_record_rows(self, monkeypatch):
        from gateway.routes.crm import forms as crm_forms

        self._on(monkeypatch, [self._row("lead", "l-1", NOW)])

        async def slow(user, *, limit):
            await asyncio.sleep(5)

        monkeypatch.setattr(crm_forms, "my_form_notices", slow)
        monkeypatch.setattr(shell, "FORM_NOTICE_TIMEOUT_S", 0.05)
        answer = run(self._crm_admin())
        assert [r["id"] for r in self._mine(answer)] == ["crm_forms:lead:l-1"]

    def test_the_notice_rows_have_their_own_cap(self, monkeypatch):
        rows = [self._row("lead", f"l-{n:02d}", NOW - timedelta(minutes=n)) for n in range(4)]
        self._on(monkeypatch, rows, notices=[
            self._notice(form_id=f"f-{n}", failed=1, failed_at=NOW - timedelta(hours=n))
            for n in range(shell.PER_APP + 1)])
        answer = run(self._crm_admin())
        ids = [r["id"] for r in self._mine(answer)]
        assert sorted(i for i in ids if ":failed:" in i) == [
            f"crm_forms:failed:f-{n}" for n in range(shell.FORM_NOTICE_MAX)]
        assert len([i for i in ids if ":lead:" in i]) == 4
        assert shell.FORM_NOTICE_MAX == 5 and "crm_forms" in answer["capped"]

    def test_the_admin_grant_is_part_of_the_cache_key(self):
        assert shell.REGISTRY["crm_forms"].hash_permission == "admin:access:manage"

    # ── UX-8 (task 5018, FX-47): the mails that wait for a reconnect ────────

    BOX = "0F2A6C3E-1111-4222-8333-444455556666"

    @classmethod
    def _mailer(cls) -> UserContext:
        """A member with CRM and Email, and no admin right."""
        return cls._member("crm", "email")

    @staticmethod
    def _mail_admin() -> UserContext:
        return UserContext(
            email=ME, role=UserRole.EMPLOYEE, organization_id=ORG,
            access=EffectiveAccess(role_granted=frozenset(
                {"feature:crm", "feature:email", "admin:access:manage"})))

    def test_a_member_without_the_email_feature_gets_no_wait_row(self, monkeypatch):
        calls = self._on(monkeypatch, [self._row("lead", "l-1", NOW)], mail="*",
                         waits=[self._wait(2)])
        answer = run(self._member())
        assert [r["id"] for r in self._mine(answer)] == ["crm_forms:lead:l-1"]
        assert "waits" not in calls

    @classmethod
    def _wait(cls, n: int, **over) -> dict:
        return {"mailbox_id": cls.BOX, "address": "me@own.test", "waiting": n,
                "last_at": NOW - timedelta(hours=2), **over}

    def test_the_owner_of_a_mailbox_gets_one_row_with_the_count(self, monkeypatch):
        calls = self._on(monkeypatch, [], mail="*", waits=[self._wait(2)])
        answer = run(self._mailer())
        assert calls["waits"] == [(ORG, ME, shell.PER_APP + 1)]
        (row,) = self._mine(answer)
        box = self.BOX.lower()
        assert row["id"] == f"crm_forms:mail_wait:{box}"
        assert (row["app"], row["kind"], row["act"], row["act_ref"]) == (
            "crm", "form_record", None, None)
        assert row["title"] == "Reconnect your mailbox. 2 thank-you mails wait."
        assert row["detail"] == "me@own.test"
        assert row["href"] == f"/email?account={box}"
        assert row["at"] == (NOW - timedelta(hours=2)).isoformat()
        assert answer["totals"]["crm_forms"] == 1 and "crm_forms" not in answer["capped"]

    def test_one_mail_reads_as_one(self, monkeypatch):
        self._on(monkeypatch, [], mail="*", waits=[self._wait(1)])
        (row,) = self._mine(run(self._mailer()))
        assert row["title"] == "Reconnect your mailbox. 1 thank-you mail waits."

    def test_a_member_who_is_no_crm_admin_gets_the_row(self, monkeypatch):
        """Criterion 6: only the owner can reconnect, so no admin right is needed."""
        user = self._mailer()
        assert not user.has_permission("admin:access:manage")
        calls = self._on(monkeypatch, [], mail="*", waits=[self._wait(3)])
        assert [r["id"] for r in self._mine(run(user))] == [
            f"crm_forms:mail_wait:{self.BOX.lower()}"]
        assert "notices" not in calls

    @pytest.mark.parametrize("mail", ["", "org-x"])
    def test_with_the_mail_flag_off_no_row_and_no_read(self, monkeypatch, mail: str):
        calls = self._on(monkeypatch, [self._row("lead", "l-1", NOW)], mail=mail,
                         waits=[self._wait(2)])
        answer = run(self._mailer())
        assert answer["sources"]["crm_forms"] == "ok"
        assert [r["id"] for r in self._mine(answer)] == ["crm_forms:lead:l-1"]
        assert "waits" not in calls

    def test_the_mail_flag_needs_the_forms_flag(self, monkeypatch):
        calls = self._on(monkeypatch, [], forms="", mail="*", waits=[self._wait(2)])
        answer = run(self._mailer())
        assert answer["sources"]["crm_forms"] == "absent" and "waits" not in calls

    @pytest.mark.parametrize("fault", ["raise", "slow"])
    def test_a_failed_wait_read_keeps_the_record_rows_and_the_notices(
        self, monkeypatch, caplog, fault: str,
    ):
        from gateway.routes.crm import form_mail

        self._on(monkeypatch, [self._row("lead", "l-1", NOW)], mail="*",
                 notices=[self._notice(failed=1, failed_at=NOW)])

        async def broken(user, *, limit):
            if fault == "slow":
                await asyncio.sleep(5)
            raise RuntimeError("asha@shop.test Thanks from Shop")

        monkeypatch.setattr(form_mail, "my_waiting_mails", broken)
        monkeypatch.setattr(shell, "FORM_NOTICE_TIMEOUT_S", 0.05)
        answer = run(self._mail_admin())
        assert answer["sources"]["crm_forms"] == "ok"
        assert sorted(r["id"] for r in self._mine(answer)) == [
            "crm_forms:failed:f-1", "crm_forms:lead:l-1"]
        (line,) = [r for r in caplog.records if r.message == "shell.needs form mail waits failed"]
        want = "RuntimeError" if fault == "raise" else "TimeoutError"
        assert line.error == want and "asha" not in str(line.__dict__).lower()

    def test_a_failed_notice_read_keeps_the_wait_row(self, monkeypatch):
        from gateway.routes.crm import forms as crm_forms

        self._on(monkeypatch, [], mail="*", waits=[self._wait(2)])

        async def broken(user, *, limit):
            raise RuntimeError("no")

        monkeypatch.setattr(crm_forms, "my_form_notices", broken)
        assert [r["id"] for r in self._mine(run(self._mail_admin()))] == [
            f"crm_forms:mail_wait:{self.BOX.lower()}"]

    def test_the_wait_rows_come_first_inside_the_notice_cap(self, monkeypatch):
        waits = [self._wait(2, mailbox_id=f"b-{n}", last_at=NOW - timedelta(days=5, hours=n))
                 for n in range(2)]
        notices = [self._notice(form_id=f"f-{n}", failed=1, failed_at=NOW - timedelta(minutes=n))
                   for n in range(shell.FORM_NOTICE_MAX)]
        self._on(monkeypatch, [], mail="*", waits=waits, notices=notices)
        answer = run(self._mail_admin())
        ids = [r["id"] for r in self._mine(answer)]
        # The older wait rows still take their place: they come first in the cap.
        assert {"crm_forms:mail_wait:b-0", "crm_forms:mail_wait:b-1"} <= set(ids)
        assert len(ids) == shell.FORM_NOTICE_MAX
        assert len([i for i in ids if ":failed:" in i]) == shell.FORM_NOTICE_MAX - 2
        assert "crm_forms" in answer["capped"]

    def test_the_wait_row_holds_no_visitor_value(self, monkeypatch):
        """The row draws only the count, the mailbox address and the time. A
        key that the read never gives stays out of the row."""
        self._on(monkeypatch, [], mail="*",
                 waits=[self._wait(2, to_address="asha@shop.test", body="Thanks Asha")])
        (row,) = self._mine(run(self._mailer()))
        assert "asha" not in str(row).lower()

    def test_the_cache_key_of_a_non_admin_does_not_change(self, monkeypatch):
        """The row is the member's own, and the answer key names the member
        (``cache._answer_key``). So UX-8 adds no part to the hash, and a flip
        of the mail flag keeps the key of a non-admin."""
        from acb_common.tenant_redis import organization_scope
        from gateway.routes.shell import cache

        self._on(monkeypatch, [], mail="*")
        plain = cache.features_hash(self._member())
        self._on(monkeypatch, [], mail="")
        assert cache.features_hash(self._member()) == plain
        assert cache.features_hash(self._crm_admin()) != plain
        with organization_scope(ORG):
            assert "a@b.test" in repr(cache._answer_key("a@b.test", 5, plain))
            assert cache._answer_key("a@b.test", 5, plain) != cache._answer_key(
                "c@b.test", 5, plain)

    @pytest.mark.parametrize(("crm", "forms"), [("*", ""), ("", "*"), ("org-x", "*"),
                                                ("*", "org-x")])
    def test_with_a_flag_off_the_source_is_absent_and_reads_nothing(
        self, monkeypatch, crm: str, forms: str,
    ):
        calls = self._on(monkeypatch, [self._row("lead", "l-1", NOW)], crm=crm, forms=forms)
        answer = run(self._member())
        assert answer["sources"]["crm_forms"] == "absent"
        assert "crm_forms" not in answer["totals"]
        assert self._mine(answer) == [] and answer["total"] == 0
        assert calls == {"access": [], "read": []}

    def test_a_member_without_the_crm_feature_is_absent(self, monkeypatch):
        calls = self._on(monkeypatch, [self._row("lead", "l-1", NOW)])
        answer = run(member("projects"))
        assert answer["sources"]["crm_forms"] == "absent"
        assert calls == {"access": [], "read": []}

    def test_a_refusal_of_the_access_rule_is_absent_and_never_failed(self, monkeypatch):
        calls = self._on(monkeypatch, [self._row("lead", "l-1", NOW)], refuse=403)
        answer = run(self._member())
        assert answer["sources"]["crm_forms"] == "absent"
        assert self._mine(answer) == []
        assert calls == {"access": [ME], "read": []}

    def test_another_error_of_the_access_rule_reads_failed(self, monkeypatch):
        self._on(monkeypatch, [self._row("lead", "l-1", NOW)], refuse=500)
        answer = run(self._member())
        assert answer["sources"]["crm_forms"] == "failed"

    def test_with_the_flag_on_each_record_is_one_form_row(self, monkeypatch):
        old, new = NOW - timedelta(hours=3), NOW - timedelta(minutes=5)
        calls = self._on(monkeypatch, [
            self._row("deal", "d-1", old, "New deal from Quote", "Big order"),
            self._row("lead", "l-1", new),
            self._row("contact", "c-1", old - timedelta(hours=1), "Repeat post", None),
        ])
        answer = run(self._member())
        assert calls["access"] == [ME]
        assert calls["read"] == [(ORG, ME, shell.PER_APP + 1)]
        assert answer["sources"]["crm_forms"] == "ok"
        assert answer["totals"]["crm_forms"] == 3
        assert "crm_forms" not in answer["capped"]
        rows = self._mine(answer)
        # The newest task first.
        assert [r["id"] for r in rows] == ["crm_forms:lead:l-1", "crm_forms:deal:d-1",
                                           "crm_forms:contact:c-1"]
        first = rows[0]
        assert (first["app"], first["title"], first["detail"]) == (
            "crm", "New lead from Contact us", "Asha Rao")
        assert (first["act"], first["act_ref"]) == (None, None)
        assert first["href"] == "/crm?tab=leads&lead=l-1"
        assert first["at"] == new.isoformat()
        assert rows[1]["href"].startswith("/crm?tab=deals&")
        assert rows[2]["href"].startswith("/crm?tab=contacts&")
        assert rows[2]["detail"] is None

    def test_the_href_is_the_one_crm_link(self, monkeypatch):
        from gateway.retrieval.sources import crm_href

        self._on(monkeypatch, [self._row(k, f"{k}-1", NOW) for k in ("lead", "contact", "deal")])
        for row in self._mine(run(self._member())):
            kind, rid = row["id"].split(":")[1:]
            assert row["href"] == crm_href(kind, rid)

    def test_more_records_than_the_cap_make_the_count_a_floor(self, monkeypatch):
        rows = [self._row("lead", f"l-{n:02d}", NOW - timedelta(minutes=n))
                for n in range(shell.PER_APP + 1)]
        self._on(monkeypatch, rows)
        answer = run(self._member())
        assert answer["totals"]["crm_forms"] == shell.PER_APP
        assert "crm_forms" in answer["capped"]
        assert len(self._mine(answer)) == shell.PER_APP
        found = asyncio.run(shell._crm_forms(self._member()))
        assert found.signals is None, "no feed card holds the row"

    def test_exactly_the_cap_is_not_a_floor(self, monkeypatch):
        self._on(monkeypatch, [self._row("lead", f"l-{n:02d}", NOW - timedelta(minutes=n))
                               for n in range(shell.PER_APP)])
        answer = run(self._member())
        assert answer["totals"]["crm_forms"] == shell.PER_APP
        assert "crm_forms" not in answer["capped"]

    def test_the_kind_comes_after_notification_and_before_needs_reply(self):
        order = [k for k, _ in sorted(shell.KIND_ORDER.items(), key=lambda kv: kv[1])]
        assert order.index("form_record") == order.index("notification") + 1
        # WN-6: the invite to WhatsApp sits between the two.
        assert order[order.index("form_record") + 1:order.index("needs_reply")] == [
            "whatsapp_invite"]
        assert "form_record" not in shell.YIELDING_KINDS
        assert shell.NEWEST_FIRST["form_record"] is True

    def test_the_source_registers_after_the_timers_and_before_providers(self):
        provider = shell.REGISTRY["crm_forms"]
        assert (provider.needs, provider.gated, provider.admin) == (True, False, False)
        assert provider.features == ("crm",)
        assert provider.permission is None and provider.handled is None
        assert provider.kinds == {"form_record"} and provider.app == "crm"
        assert shell.source_app("crm_forms") == "crm"
        order = [p.source for p in shell.needs_providers()]
        assert order.index("crm_forms") == order.index("studio_timers") + 1
        assert order.index("crm_forms") == order.index("providers") - 1
        assert order[-1] == "approvals"

    def test_the_provider_writes_no_sql(self):
        source = inspect.getsource(shell._crm_forms) + inspect.getsource(shell._crm_form_rows)
        assert "text(" not in source and "SELECT" not in source.upper()
        assert "my_form_records" in source

    def test_the_kind_is_in_each_place_a_feed_kind_must_be(self):
        from gateway.reach import classes
        from gateway.routes.shell import feed, feed_rank, prefs

        assert (feed_rank.BASE["notification"] > feed_rank.BASE["form_record"]
                > feed_rank.BASE["needs_reply"])
        assert feed_rank.group("form_record", {}, NOW, NOW.date()) == "needs_you"
        assert "form_record" in prefs.feed_kinds()
        assert classes.REACH_CLASS["form_record"] == "none"
        key, line = feed.why("form_record", {}, NOW, NOW, UTC, NOW.date())
        assert key == "form_record" and "{" not in line


_CONTROL_PLANE = Path(__file__).resolve().parents[2] / "workbench" / "control_plane" / "src"


def _ts_list(path: Path, head: str) -> list[str]:
    """The quoted names of one TypeScript list or record, from *head* to its end."""
    text = path.read_text(encoding="utf-8")
    start = text.index(head)
    end = text.index("};" if head.rstrip().endswith("{") else "];", start)
    body = re.sub(r"//[^\n]*", "", text[start + len(head):end])
    return re.findall(r'^\s*"?([a-z_]+)"?\s*[:,]', body, re.MULTILINE)


class TestTheClientKnowsEachKind:
    """E9c P1: the bell draws a row only for a kind of the client
    ``KIND_ORDER`` (``needs.ts`` ``isItem``), while the badge counts each row
    of the server. So a server kind with no client line is a row that the
    badge counts and the bell never shows. Mutation: take ``timer_soon`` out
    of the client ``KIND_ORDER``, and this fails."""

    def test_each_server_kind_is_in_the_client_kind_order(self):
        client = _ts_list(_CONTROL_PLANE / "lib" / "shell" / "needs.ts",
                          "export const KIND_ORDER: readonly NeedsKind[] = [")
        server = [k for k, _ in sorted(shell.KIND_ORDER.items(), key=lambda kv: kv[1])]
        assert client == server

    def test_each_server_kind_has_a_label(self):
        labels = _ts_list(_CONTROL_PLANE / "lib" / "shell" / "myDay.ts",
                          "export const KIND_LABELS: Readonly<Record<NeedsKind, string>> = {")
        assert set(shell.KIND_ORDER) <= set(labels)


def _ts_source_kinds(path: Path) -> dict[str, list[str]]:
    """The ``NEEDS_SOURCE_KINDS`` record of ``needs.ts``: each source and its list of kinds."""
    text = path.read_text(encoding="utf-8")
    head = "export const NEEDS_SOURCE_KINDS: Readonly<Record<NeedsSource, readonly NeedsKind[]>> = {"
    start = text.index(head)
    body = re.sub(r"//[^\n]*", "", text[start + len(head):text.index("};", start)])
    return {m.group(1): re.findall(r'"([a-z_]+)"', m.group(2))
            for m in re.finditer(r"^\s*([a-z_]+):\s*\[([^\]]*)\]", body, re.MULTILINE)}


class TestTheClientKindsOfEachSource:
    """WS-STU I10a-3 (P2 of the I10a-2b review). ``countsByApp`` counts a row
    on a source only when the row's kind is a kind of that source
    (``NEEDS_SOURCE_KINDS``). So the client list of each source must equal the
    ``kinds`` of its server ``Provider``. A server kind that the client does
    not list drops out of the badge, and a kind of another source on the same
    app joins it. Mutation: add ``connection_broken`` to the client list of
    ``integrations``, and this fails."""

    def test_each_mapped_source_lists_the_kinds_of_its_server_provider(self):
        needs_ts = _CONTROL_PLANE / "lib" / "shell" / "needs.ts"
        client_apps = dict(re.findall(
            r'^\s*([a-z_]+):\s*"([a-z_]+)",',
            re.sub(r"//[^\n]*", "", needs_ts.read_text(encoding="utf-8").split(
                "export const NEEDS_SOURCE_APP = {", 1)[1].split("}", 1)[0]),
            re.MULTILINE))
        kinds = _ts_source_kinds(needs_ts)
        assert client_apps, "the parse of NEEDS_SOURCE_APP found no source"
        assert set(kinds) == set(client_apps)
        for source in client_apps:
            assert sorted(kinds[source]) == sorted(shell.REGISTRY[source].kinds), source

    def test_a_broken_connection_source_stays_out_of_the_map(self):
        """G2 of I10a-2b: ``studio_connections`` has no count of its own."""
        kinds = _ts_source_kinds(_CONTROL_PLANE / "lib" / "shell" / "needs.ts")
        assert "studio_connections" not in kinds
        assert all("connection_broken" not in v for v in kinds.values())


class TestApprovalRecordTitle:
    """An ``approval.record`` card shows its payload summary (task 6288)."""

    @staticmethod
    def _title(action: str, payload: object = None) -> str:
        row: dict = {"action": action}
        if payload is not None:
            row["payload"] = payload
        return shell._action_title(row)

    @pytest.mark.parametrize("summary", [
        "PO 4471 to Kaveri Precision Industries for 1,200 bearings",
        "Leave for Meera Nair, 3 days from 14 Jan",
        "10 percent discount for ops@kaveri-precision.example",
    ])
    def test_the_summary_is_the_title(self, summary):
        payload = {"kind": "purchase_order", "summary": f"  {summary}  ", "args": {}}
        assert self._title("approval.record", payload) == summary

    def test_a_blank_summary_falls_back_to_the_kind_in_words(self):
        payload = {"kind": "leave_request", "summary": "   ", "args": {}}
        assert self._title("approval.record", payload) == "Leave request"

    def test_no_payload_falls_back_to_the_old_title(self):
        assert self._title("approval.record") == "Approval record"
        assert self._title("approval.record", {"summary": 7, "kind": 3}) == "Approval record"

    def test_other_actions_keep_their_titles(self):
        payload = {"summary": "Not a title", "targets": [{"chat_id": "c1"}]}
        assert self._title("whatsapp.broadcast", payload) == \
            "Send a WhatsApp broadcast to 1 chat"
        assert self._title("app.send_quote", payload) == "Run send quote for an app"

    def test_a_long_summary_is_capped(self):
        title = self._title("approval.record", {"summary": "x" * 500})
        assert len(title) == 120
        assert title.endswith("…")
