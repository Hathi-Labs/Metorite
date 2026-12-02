"""NS-3 slice A, R8: GET /shell/needs on a REAL Postgres (navigation_shell.md
NS-3, done-when 3 and 4).

The shell route adds no SQL. It calls each app's own authorized read. So this
runs the WHOLE route, with each app's real SQL, on the phase-4-promoted
catalog of `test_h3_rls_promotion_rehearsal.py`. It connects as the
NON-privileged role with RLS forced (`_as_member`, as
`test_shell_search_email_r8.py` does). Two members of ONE organization, and
one row of the other organization:

* **My Tasks.** The member's own overdue task and task due today return. The
  other member's PRIVATE overdue task (in their personal project) never
  returns. Nor does an overdue task assigned to the other member only.
* **Projects.** The member's unread notification returns. The other member's
  notification, on a task the member can see, never returns.
* **Email.** The member's own needs-reply thread returns. The other member's
  mailbox, with a needs-reply thread of its own, never returns. Nor does the
  member's own SNOOZED, JUNK or ARCHIVED thread: the feed reads the digest's
  live threads (`digest._LIVE_THREAD`). Archive is "dealt with", as in Reply
  Zero.
* **The other organization.** Its task, assigned to the member's address,
  never returns: RLS and the lens's tenant bind each hold it out.
* **Approvals** (`TestTheApprovalsQueue`, NS-3 slice C). Each org's queue
  is seeded through the broker's own `enqueue`, as the app role, under
  `bind_tenant`. An org admin who holds `feature:approvals` sees that org's
  pending actions, and the other org's never. A member who holds the
  feature and is not an admin gets none, and neither does a member without
  the feature. The other org's row is real: its own admin sees it.
* **The two bounded reads** (`TestTheLensDueRead`). A third member holds more
  due work than the cap. The lens read gives the oldest deadlines first and
  stops at the cap. It leaves out what the Python rule calls not mine to act
  on (SOMEDAY, TRASH, a backlog lane, a closed lane), and keeps a stated DONE
  on an open lane and a WAITING task. The email read gives the threads that
  waited longest, and stops at the cap.

Each source a member holds must read ``ok``. A provider that FAILED also
returns no row, so an empty answer alone would pass on a broken build.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth.permissions import EffectiveAccess
from acb_auth.roles import UserContext, UserRole
from gateway.routes.shell import needs as shell
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

# The catalog, the app role, the seed helpers and the binding, shared rather
# than copied. Fixtures are used by name, so the import is load-bearing.
from tests.unit.test_email_keep_separate import (  # noqa: F401
    _DB_GATE,
    _account,
    _as_member,
    _mail,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ME = f"needs-me-{TAG}@ns3.test"
OTHER = f"needs-other-{TAG}@ns3.test"
BUSY = f"needs-busy-{TAG}@ns3.test"
ZONED = f"needs-zoned-{TAG}@ns3.test"
#: Fourteen hours ahead of UTC, so the member's date and the UTC date
#: differ for ten hours of every day, and their midnights always differ.
ZONE = "Pacific/Kiritimati"
#: The suite's one instant. Every seed reads it, and ``_one_instant`` freezes
#: the two clocks the route reads to it: the feed's split (``shell._now``)
#: and the lens read's "today" (``personal.datetime``). Each seed once read
#: its own ``datetime.now``, so a run that came late in the day called the
#: task "due today, and not yet" overdue (the #948 flake, on a real database).
NOW = datetime.now(UTC)


class _Meta(type):
    def __instancecheck__(cls, obj: object) -> bool:
        # A real datetime from the driver is still a datetime to the code.
        return isinstance(obj, _REAL_DATETIME)


_REAL_DATETIME = datetime


class _Frozen(datetime, metaclass=_Meta):
    @classmethod
    def now(cls, tz=None):  # type: ignore[override]
        return NOW.astimezone(tz) if tz else NOW.astimezone(UTC).replace(tzinfo=None)


@pytest.fixture(autouse=True)
def _one_instant(monkeypatch):
    """The route's clocks read ``NOW``, the instant the seeds read."""
    from gateway.routes.projects import personal

    monkeypatch.setattr(shell, "_now", lambda: NOW)
    monkeypatch.setattr(personal, "datetime", _Frozen)


#: The sources of a member with Projects and Email, and no Approvals.
#: WS-66 RM-2b: `reminders` is a needs source, absent while the flag is off.
SOURCES = {"tasks": "ok", "reminders": "absent", "studio": "absent", "approvals": "absent",
           "projects": "ok", "email": "ok", "providers": "absent",
           "integrations": "absent"}


def _member(email: str, *extra: str, is_admin: bool = False) -> UserContext:
    features = {"feature:projects", "feature:email", *(f"feature:{f}" for f in extra)}
    if is_admin:
        features.add(shell.ADMIN_PERMISSION)
    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=EffectiveAccess(role_granted=frozenset(features)),
    )


def _project(c, *, org: str, name: str, owner: str | None = None,
             grant_org: bool = False) -> tuple[str, str]:
    """One project and its one lane. ``owner`` makes it a personal project."""
    project, lane = str(uuid.uuid4()), str(uuid.uuid4())
    c.execute(text(
        "INSERT INTO pm_projects (id, organization_id, name, source, created_by, "
        "owns_statuses, personal_owner) VALUES (CAST(:p AS uuid), CAST(:o AS uuid), "
        ":n, 'manual', :by, true, :own)"),
        {"p": project, "o": org, "n": name, "by": owner or ME, "own": owner})
    c.execute(text(
        "INSERT INTO pm_task_statuses (id, project_id, name, position, category, "
        "is_default) VALUES (CAST(:s AS uuid), CAST(:p AS uuid), 'To do', 1, "
        "'todo', true)"), {"s": lane, "p": project})
    if grant_org:
        c.execute(text(
            "INSERT INTO pm_project_grants (project_id, subject, created_by, "
            "organization_id) VALUES (CAST(:p AS uuid), 'org', :by, CAST(:o AS uuid))"),
            {"p": project, "by": ME, "o": org})
    return project, lane


def _lane(c, *, project: str, name: str, category: str, position: int) -> str:
    lane = str(uuid.uuid4())
    c.execute(text(
        "INSERT INTO pm_task_statuses (id, project_id, name, position, category, "
        "is_default) VALUES (CAST(:s AS uuid), CAST(:p AS uuid), :n, :pos, :cat, "
        "false)"), {"s": lane, "p": project, "n": name, "pos": position, "cat": category})
    return lane


def _stated(c, *, org: str, task: str, email: str, disposition: str) -> None:
    c.execute(text(
        "INSERT INTO pm_task_personal (task_id, member_email, disposition, "
        "organization_id) VALUES (CAST(:t AS uuid), :e, :d, CAST(:o AS uuid))"),
        {"t": task, "e": email, "d": disposition, "o": org})


def _task(c, *, org: str, project: str, lane: str, title: str, due: datetime,
          assignee: str | None, number: int) -> str:
    task = str(uuid.uuid4())
    c.execute(text(
        "INSERT INTO pm_tasks (id, organization_id, project_id, root_project_id, "
        "status_id, title, source, created_by, task_number, due_at) VALUES "
        "(CAST(:t AS uuid), CAST(:o AS uuid), CAST(:p AS uuid), CAST(:p AS uuid), "
        "CAST(:s AS uuid), :ti, 'manual', :by, :n, :due)"),
        {"t": task, "o": org, "p": project, "s": lane, "ti": title, "by": ME,
         "n": number, "due": due})
    if assignee:
        c.execute(text(
            "INSERT INTO pm_task_assignees (task_id, assignee, assigned_by, "
            "organization_id) VALUES (CAST(:t AS uuid), :a, :by, CAST(:o AS uuid))"),
            {"t": task, "a": assignee, "by": OTHER, "o": org})
    return task


def _notification(c, *, org: str, recipient: str, task: str, actor: str) -> str:
    return str(c.execute(text(
        "INSERT INTO pm_notifications (recipient, kind, task_id, actor, "
        "organization_id) VALUES (:r, 'assigned', CAST(:t AS uuid), :a, "
        "CAST(:o AS uuid)) RETURNING id"),
        {"r": recipient, "t": task, "a": actor, "o": org}).scalar_one())


def _needs_reply(c, *, org: str, account: str, thread: str, message: str,
                 at: datetime) -> None:
    c.execute(text(
        "INSERT INTO email_thread_status (account_id, thread_id, status, "
        "last_message_id, last_message_at, reason, organization_id) VALUES "
        "(CAST(:a AS uuid), :t, 'NEEDS_REPLY', CAST(:m AS uuid), :at, 'asked', "
        "CAST(:o AS uuid))"),
        {"a": account, "t": thread, "m": message, "at": at, "o": org})


@pytest.fixture(scope="module")
def seeded(promoted):  # noqa: F811
    """The rows, seeded as the superuser, so the route's reads are the first
    the app role makes."""
    p = promoted
    org, elsewhere = p.org_b, p.org_a
    now = NOW
    midnight = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), tzinfo=UTC)
    later_today = now + (midnight - now) / 2
    ids: dict[str, str] = {}
    with p.admin_engine.begin() as c:
        for email in (ME, OTHER):
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, "
                "organization_id) VALUES (:e, :e, 'employee', 'active', "
                "CAST(:o AS uuid))"), {"e": email, "o": org})
        shared, lane = _project(c, org=org, name=f"Launch {TAG}", grant_org=True)
        private, plane = _project(c, org=org, name=f"Theirs {TAG}", owner=OTHER)
        ids["overdue"] = _task(c, org=org, project=shared, lane=lane,
                               title="Ship the extruder", due=now - timedelta(days=2),
                               assignee=ME, number=1)
        ids["today"] = _task(c, org=org, project=shared, lane=lane,
                             title="Call the supplier", due=later_today,
                             assignee=ME, number=2)
        ids["later"] = _task(c, org=org, project=shared, lane=lane,
                             title="Plan the launch", due=now + timedelta(days=5),
                             assignee=ME, number=3)
        ids["their_private"] = _task(c, org=org, project=private, lane=plane,
                                     title="Their private overdue task",
                                     due=now - timedelta(days=1), assignee=None, number=4)
        ids["their_assigned"] = _task(c, org=org, project=shared, lane=lane,
                                      title="Their assigned overdue task",
                                      due=now - timedelta(days=1), assignee=OTHER, number=5)
        far, flane = _project(c, org=elsewhere, name=f"Elsewhere {TAG}", grant_org=True)
        ids["elsewhere"] = _task(c, org=elsewhere, project=far, lane=flane,
                                 title="Other org overdue task",
                                 due=now - timedelta(days=1), assignee=ME, number=6)
        ids["note_mine"] = _notification(c, org=org, recipient=ME,
                                         task=ids["overdue"], actor=OTHER)
        ids["note_theirs"] = _notification(c, org=org, recipient=OTHER,
                                           task=ids["their_assigned"], actor=ME)

    ids["mine"] = _account(p.admin_engine, org=org, owner=ME, default=True)
    ids["theirs"] = _account(p.admin_engine, org=org, owner=OTHER, default=True)
    ids["mail_mine"] = _mail(p.admin_engine, org=org, account_id=ids["mine"],
                             sender="priya@x.test", subject="Quote for 40 units",
                             thread=f"th-mine-{TAG}", minutes_ago=90)
    ids["mail_theirs"] = _mail(p.admin_engine, org=org, account_id=ids["theirs"],
                               sender="priya@x.test", subject="Their secret quote",
                               thread=f"th-theirs-{TAG}", minutes_ago=30)
    # The member's own threads that the email app does not count as live: a
    # snoozed one and one in junk. Older than the live one, so a feed that
    # kept them would put them FIRST.
    ids["mail_snoozed"] = _mail(p.admin_engine, org=org, account_id=ids["mine"],
                                sender="priya@x.test", subject="Snoozed for later",
                                thread=f"th-snoozed-{TAG}", minutes_ago=300)
    ids["mail_junk"] = _mail(p.admin_engine, org=org, account_id=ids["mine"],
                             sender="spam@x.test", subject="You won a prize",
                             folder="junk", thread=f"th-junk-{TAG}", minutes_ago=400)
    ids["mail_archived"] = _mail(p.admin_engine, org=org, account_id=ids["mine"],
                                 sender="priya@x.test", subject="Dealt with already",
                                 folder="archive", thread=f"th-archived-{TAG}",
                                 minutes_ago=500)
    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE email_messages SET snoozed_until = now() + interval '1 day' "
            "WHERE id = CAST(:m AS uuid)"), {"m": ids["mail_snoozed"]})
        _needs_reply(c, org=org, account=ids["mine"], thread=f"th-mine-{TAG}",
                     message=ids["mail_mine"], at=now - timedelta(minutes=90))
        _needs_reply(c, org=org, account=ids["theirs"], thread=f"th-theirs-{TAG}",
                     message=ids["mail_theirs"], at=now - timedelta(minutes=30))
        _needs_reply(c, org=org, account=ids["mine"], thread=f"th-snoozed-{TAG}",
                     message=ids["mail_snoozed"], at=now - timedelta(minutes=300))
        _needs_reply(c, org=org, account=ids["mine"], thread=f"th-junk-{TAG}",
                     message=ids["mail_junk"], at=now - timedelta(minutes=400))
        _needs_reply(c, org=org, account=ids["mine"], thread=f"th-archived-{TAG}",
                     message=ids["mail_archived"], at=now - timedelta(minutes=500))
    return ids


@pytest.fixture(scope="module")
def busy(promoted):  # noqa: F811
    """A third member with more due work and more waiting mail than the cap."""
    p = promoted
    org = p.org_b
    now = NOW
    out: dict[str, object] = {}
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, "
            "organization_id) VALUES (:e, :e, 'employee', 'active', "
            "CAST(:o AS uuid))"), {"e": BUSY, "o": org})
        project, todo = _project(c, org=org, name=f"Busy {TAG}", grant_org=True)
        backlog = _lane(c, project=project, name="Backlog", category="backlog", position=0)
        done = _lane(c, project=project, name="Done", category="done", position=9)

        def due(days: int) -> datetime:
            return now - timedelta(days=days)

        def make(title: str, days: int, lane: str, number: int) -> str:
            return _task(c, org=org, project=project, lane=lane, title=title,
                         due=due(days), assignee=BUSY, number=number)

        # Not mine to act on: each is OLDER than every row that returns, so
        # a read that kept one would put it first.
        someday = make("Stated someday", 40, todo, 100)
        _stated(c, org=org, task=someday, email=BUSY, disposition="SOMEDAY")
        trash = make("Stated trash", 39, todo, 101)
        _stated(c, org=org, task=trash, email=BUSY, disposition="TRASH")
        reference = make("Stated reference", 41, todo, 106)
        _stated(c, org=org, task=reference, email=BUSY, disposition="REFERENCE")
        make("Unstated in backlog", 38, backlog, 102)
        closed = make("Closed lane", 37, done, 103)
        _stated(c, org=org, task=closed, email=BUSY, disposition="NEXT")
        # Mine to act on.
        reopened = make("Stated done on an open lane", 31, todo, 104)
        _stated(c, org=org, task=reopened, email=BUSY, disposition="DONE")
        waiting = make("Stated waiting", 30, todo, 105)
        _stated(c, org=org, task=waiting, email=BUSY, disposition="WAITING")
        # Seventeen plain overdue tasks, so the cap of 15 cuts the list.
        # Inserted newest deadline first, so creation order is no help.
        plain = [make(f"Plain {d}", d, todo, 200 + d) for d in range(1, 18)]
        # Seventeen unread notifications, so the bell's own count is past the
        # cap too (`totals`, navigation_shell.md §3.2c).
        for _ in range(17):
            _notification(c, org=org, recipient=BUSY, task=plain[0], actor="lead@x.test")
    out["expected_tasks"] = [reopened, waiting, *[plain[d - 1] for d in range(17, 4, -1)]]

    box = _account(p.admin_engine, org=org, owner=BUSY, default=True)
    threads = []
    for n in range(17):
        minutes = 10 + 10 * n
        mail = _mail(p.admin_engine, org=org, account_id=box, sender="a@x.test",
                     subject=f"Thread {n}", thread=f"th-busy-{n}-{TAG}", minutes_ago=minutes)
        threads.append((f"th-busy-{n}-{TAG}", mail, now - timedelta(minutes=minutes)))
    with p.admin_engine.begin() as c:
        for thread, mail, at in threads:
            _needs_reply(c, org=org, account=box, thread=thread, message=mail, at=at)
    # The longest wait first: thread 16 (170 minutes) down to thread 2.
    out["expected_mail"] = [f"email:{box}:th-busy-{n}-{TAG}" for n in range(16, 1, -1)]
    out["box"] = box
    return out


async def _needs(p, monkeypatch, user: UserContext, org: str | None = None) -> dict:
    # Room for a cold database. The `sources` check proves each provider ran.
    monkeypatch.setattr(shell, "PROVIDER_TIMEOUT_S", 30.0)
    monkeypatch.setattr(shell, "TOTAL_BUDGET_S", 90.0)
    monkeypatch.setattr(shell, "MAILBOX_TIMEOUT_S", 30.0)
    async with _as_member(p, org or p.org_b):
        return await shell.shell_needs(limit=50, user=user)


class TestTheFeedOnARealDatabase:
    async def test_the_members_own_needs_return_in_order(self, promoted, seeded, monkeypatch):  # noqa: F811
        answer = await _needs(promoted, monkeypatch, _member(ME))
        assert answer["sources"] == SOURCES
        assert [i["id"] for i in answer["items"]] == [
            f"tasks:{seeded['overdue']}",
            f"tasks:{seeded['today']}",
            f"projects:{seeded['note_mine']}",
            f"email:{seeded['mine']}:th-mine-{TAG}",
        ]
        rows = {i["kind"]: i for i in answer["items"]}
        assert rows["overdue"]["title"] == "Ship the extruder"
        assert rows["overdue"]["detail"] == f"Launch {TAG}"
        assert rows["overdue"]["href"] == f"/projects?task={seeded['overdue']}"
        assert (rows["overdue"]["act"], rows["overdue"]["act_ref"]) == ("done", seeded["overdue"])
        assert rows["notification"]["title"] == (
            f"{OTHER.split('@')[0]} assigned you #1 Ship the extruder")
        assert (rows["notification"]["act"], rows["notification"]["act_ref"]) == (
            "read", seeded["note_mine"])
        assert rows["needs_reply"]["title"] == "Quote for 40 units"
        assert rows["needs_reply"]["href"] == (
            f"/email?email={seeded['mail_mine']}&account={seeded['mine']}")
        assert answer["count"] == 4

    async def test_another_members_rows_never_return(self, promoted, seeded, monkeypatch):  # noqa: F811
        answer = await _needs(promoted, monkeypatch, _member(ME))
        assert answer["sources"] == SOURCES
        got = " ".join(i["id"] + " " + i["title"] for i in answer["items"])
        for key in ("their_private", "their_assigned", "elsewhere", "note_theirs",
                    "theirs", "mail_theirs"):
            assert seeded[key] not in got, key
        assert "Their" not in got and "Other org" not in got

    async def test_the_other_member_sees_their_own_and_not_mine(self, promoted, seeded, monkeypatch):  # noqa: F811
        # Non-vacuity: the rows held out above are real and readable by their
        # owner, so the negative case is not an empty table.
        answer = await _needs(promoted, monkeypatch, _member(OTHER))
        assert answer["sources"] == SOURCES
        got = [i["id"] for i in answer["items"]]
        assert f"tasks:{seeded['their_private']}" in got
        assert f"tasks:{seeded['their_assigned']}" in got
        assert f"projects:{seeded['note_theirs']}" in got
        assert f"email:{seeded['theirs']}:th-theirs-{TAG}" in got
        assert f"tasks:{seeded['overdue']}" not in got
        assert f"projects:{seeded['note_mine']}" not in got


@contextmanager
def _bound(org: str):
    from acb_common.db import bind_tenant, release_tenant

    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


@pytest.fixture
def queue(promoted, app_engine, monkeypatch):  # noqa: F811
    """One pending action in each org, written by the broker's own
    ``enqueue`` as the NON-privileged role, under ``bind_tenant``. The
    broker's sync sessions open as that role for the whole test, so the
    feed's read of the queue is the app role's too."""
    from acb_graph import db as graph_db
    from action_broker import AuthorityTier, enqueue, propose

    factory = sessionmaker(bind=app_engine, expire_on_commit=False, future=True)
    monkeypatch.setattr(graph_db, "_session_factory", lambda: factory)
    tag = uuid.uuid4().hex[:8]
    ids: dict[str, str] = {}
    for key, org, actor, action in (
        ("mine", promoted.org_b, "agent:email-assistant", "crm.zoho_update"),
        ("elsewhere", promoted.org_a, "agent:other-org", "crm.zoho_delete"),
    ):
        proposal = propose(actor, action, f"lead:{tag}-{key}", {"args": {}},
                           authority=AuthorityTier.SUGGEST)
        with _bound(org):
            row_id = enqueue(proposal)
        assert row_id == str(proposal.id), f"the {key} enqueue wrote nothing"
        ids[key] = row_id
    return ids


class TestTheApprovalsQueue:
    async def test_an_approver_sees_their_orgs_queue_and_not_the_other_orgs(
        self, promoted, seeded, queue, monkeypatch,  # noqa: F811
    ):
        answer = await _needs(promoted, monkeypatch, _member(ME, "approvals", is_admin=True))
        assert answer["sources"]["approvals"] == "ok"
        got = [i for i in answer["items"] if i["app"] == "approvals"]
        assert f"approvals:{queue['mine']}" in [i["id"] for i in got]
        assert f"approvals:{queue['elsewhere']}" not in [i["id"] for i in got]
        assert "other org" not in " ".join(i["detail"] or "" for i in got)
        mine = next(i for i in got if i["id"] == f"approvals:{queue['mine']}")
        assert (mine["kind"], mine["href"], mine["act"], mine["act_ref"]) == (
            "approval", "/approvals", None, None)
        assert mine["title"] == "Change a record in Zoho CRM"
        assert mine["detail"] == "Proposed by the email assistant agent"
        # The order: an approval sits right after the overdue rows.
        kinds = [i["kind"] for i in answer["items"]]
        assert kinds.index("approval") > kinds.index("overdue")
        assert kinds.index("approval") < kinds.index("due_today")

    async def test_a_member_with_the_feature_who_is_not_an_admin_gets_none(
        self, promoted, seeded, queue, monkeypatch,  # noqa: F811
    ):
        # Owner decision, 2026-10-10: only an org admin gets approval rows.
        answer = await _needs(promoted, monkeypatch, _member(ME, "approvals"))
        assert answer["sources"] == SOURCES
        assert not [i for i in answer["items"] if i["app"] == "approvals"]

    async def test_a_member_without_the_gate_gets_no_pending_action(
        self, promoted, seeded, queue, monkeypatch,  # noqa: F811
    ):
        answer = await _needs(promoted, monkeypatch, _member(ME))
        assert answer["sources"] == SOURCES
        assert not [i for i in answer["items"] if i["app"] == "approvals"]

    async def test_the_other_orgs_row_is_real_for_its_own_approver(
        self, promoted, queue, monkeypatch,  # noqa: F811
    ):
        # Non-vacuity: the row held out above is in the table, and the
        # approver of its own org reads it.
        answer = await _needs(promoted, monkeypatch, _member(ME, "approvals", is_admin=True),
                              org=promoted.org_a)
        got = [i["id"] for i in answer["items"] if i["app"] == "approvals"]
        assert f"approvals:{queue['elsewhere']}" in got
        assert f"approvals:{queue['mine']}" not in got


class TestTheLensDueRead:
    async def test_the_oldest_deadlines_first_and_only_work_still_mine(
        self, promoted, busy, monkeypatch,  # noqa: F811
    ):
        answer = await _needs(promoted, monkeypatch, _member(BUSY))
        assert answer["sources"] == SOURCES
        tasks = [i["id"] for i in answer["items"] if i["app"] == "tasks"]
        assert tasks == [f"tasks:{t}" for t in busy["expected_tasks"]]
        assert len(tasks) == shell.PER_APP

    async def test_the_lens_read_alone_is_bounded_and_ordered(
        self, promoted, busy,  # noqa: F811
    ):
        from gateway.routes.projects.personal import my_due_tasks

        async with _as_member(promoted, promoted.org_b):
            answer = await my_due_tasks(_member(BUSY), limit=5)
        assert [r["id"] for r in answer["rows"]] == busy["expected_tasks"][:5]
        assert [r["disposition"] for r in answer["rows"][:2]] == ["NEXT", "WAITING"]

    async def test_the_threads_that_waited_longest_and_no_more_than_the_cap(
        self, promoted, busy, monkeypatch,  # noqa: F811
    ):
        answer = await _needs(promoted, monkeypatch, _member(BUSY))
        mail = [i["id"] for i in answer["items"] if i["app"] == "email"]
        assert mail == busy["expected_mail"]

    async def test_each_count_past_the_cap_is_true_or_marked_a_floor(
        self, promoted, busy, monkeypatch,  # noqa: F811
    ):
        # 19 due tasks, 17 threads and 17 unread notifications. Each list
        # stops at 15. Email and Projects send their apps' own counts. The
        # lens read has no count, so Tasks says 15 and is marked a floor.
        answer = await _needs(promoted, monkeypatch, _member(BUSY))
        assert answer["sources"] == SOURCES
        assert answer["totals"] == {"tasks": shell.PER_APP, "projects": 17, "email": 17}
        assert answer["capped"] == ["tasks"]
        assert len([i for i in answer["items"] if i["app"] == "email"]) == shell.PER_APP


@pytest.fixture(scope="module")
def zoned(promoted):  # noqa: F811
    """A member with a stored zone of +14, and one task each side of the
    start of their tomorrow, 30 minutes away from it."""
    from zoneinfo import ZoneInfo

    p = promoted
    org = p.org_b
    local_today = NOW.astimezone(ZoneInfo(ZONE)).date()
    bound = datetime.combine(local_today + timedelta(days=1), datetime.min.time(),
                             tzinfo=ZoneInfo(ZONE))
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, "
            "organization_id) VALUES (:e, :e, 'employee', 'active', "
            "CAST(:o AS uuid))"), {"e": ZONED, "o": org})
        c.execute(text(
            "INSERT INTO user_settings (user_id, timezone, organization_id) "
            "VALUES (:e, :z, CAST(:o AS uuid))"), {"e": ZONED, "z": ZONE, "o": org})
        project, lane = _project(c, org=org, name=f"Zoned {TAG}", grant_org=True)
        late_today = _task(c, org=org, project=project, lane=lane,
                           title="Due late on my today", due=bound - timedelta(minutes=30),
                           assignee=ZONED, number=300)
        early_tomorrow = _task(c, org=org, project=project, lane=lane,
                               title="Due early on my tomorrow",
                               due=bound + timedelta(minutes=30),
                               assignee=ZONED, number=301)
    return {"today": local_today.isoformat(), "in": late_today, "out": early_tomorrow}


class TestTheMembersZone:
    async def test_today_is_the_members_today_not_utcs(self, promoted, zoned):  # noqa: F811
        # Whatever the hour of the run, the UTC midnight is 10 hours from the
        # member's, so one of the two tasks would change sides under UTC.
        from gateway.routes.projects.personal import my_due_tasks

        async with _as_member(promoted, promoted.org_b):
            answer = await my_due_tasks(_member(ZONED), limit=15)
        assert answer["timezone"] == ZONE
        assert answer["today"] == zoned["today"]
        got = [r["id"] for r in answer["rows"]]
        assert zoned["in"] in got
        assert zoned["out"] not in got


# ── WS-66 RM-2b: the reminders, on a real database ──────────────────────────


@pytest.fixture
def reminders_on(monkeypatch):
    from types import SimpleNamespace

    from gateway.routes.projects import reminders as rm

    monkeypatch.setattr(rm, "get_settings", lambda: SimpleNamespace(calendar_reminders=True))


def _reminder(c, *, org: str, member: str, title: str, state: str = "due",
              step: str | None = "fired") -> str:
    """One reminder as the superuser, with the ledger row that sets its card."""
    rid = str(c.execute(text(
        "INSERT INTO reminders (organization_id, member_email, title, kind, fire_at, "
        "state, cycles) VALUES (CAST(:o AS uuid), :m, :t, 'action', :at, :s, 0) "
        "RETURNING id"),
        {"o": org, "m": member, "t": title, "at": NOW - timedelta(minutes=5),
         "s": state}).scalar_one())
    if step:
        c.execute(text(
            "INSERT INTO reminder_events (organization_id, reminder_id, at, event) "
            "VALUES (CAST(:o AS uuid), CAST(:r AS uuid), :at, :e)"),
            {"o": org, "r": rid, "at": NOW - timedelta(minutes=5), "e": step})
    return rid


@pytest.fixture
def world_reminders(promoted):  # noqa: F811
    p = promoted
    ids: dict[str, str] = {}
    with p.admin_engine.begin() as c:
        ids["due"] = _reminder(c, org=p.org_b, member=ME, title=f"Due {TAG}")
        ids["check"] = _reminder(c, org=p.org_b, member=ME, title=f"Check {TAG}",
                                 step="check_back")
        ids["lost"] = _reminder(c, org=p.org_b, member=ME, title=f"Lost {TAG}",
                                state="unconfirmed", step="gave_up")
        ids["scheduled"] = _reminder(c, org=p.org_b, member=ME, title=f"Later {TAG}",
                                     state="scheduled", step=None)
        ids["other"] = _reminder(c, org=p.org_b, member=OTHER, title=f"Other {TAG}")
        # The same address in ANOTHER org (org A): a different company.
        ids["elsewhere"] = _reminder(c, org=p.org_a, member=ME, title=f"Elsewhere {TAG}")
    yield ids
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM reminders WHERE id = ANY(CAST(:i AS uuid[]))"),
                  {"i": list(ids.values())})


class TestTheReminderBell:
    async def test_the_member_sees_only_their_own_open_reminders(
        self, promoted, world_reminders, reminders_on, monkeypatch,  # noqa: F811
    ):
        w = world_reminders
        answer = await _needs(promoted, monkeypatch, _member(ME))
        assert answer["sources"]["reminders"] == "ok"
        rows = {i["id"]: i for i in answer["items"] if i["app"] == "calendar"}
        # Member B (OTHER), org A (the same address) and a scheduled row never show.
        assert set(rows) == {f"reminders:{w[k]}" for k in ("due", "check", "lost")}
        assert rows[f"reminders:{w['due']}"]["kind"] == "reminder_due"
        assert rows[f"reminders:{w['due']}"]["href"] == (
            f"/chat?do=new-chat&reminder={w['due']}")
        assert rows[f"reminders:{w['check']}"]["kind"] == "reminder_check"
        assert rows[f"reminders:{w['lost']}"]["kind"] == "reminder_unconfirmed"
        assert answer["totals"]["reminders"] == 3

    async def test_member_b_never_sees_member_as_reminder(
        self, promoted, world_reminders, reminders_on, monkeypatch,  # noqa: F811
    ):
        w = world_reminders
        answer = await _needs(promoted, monkeypatch, _member(OTHER))
        rows = [i["id"] for i in answer["items"] if i["app"] == "calendar"]
        assert rows == [f"reminders:{w['other']}"]
        titles = " ".join(i["title"] for i in answer["items"])
        assert f"Due {TAG}" not in titles and f"Elsewhere {TAG}" not in titles

    async def test_org_b_never_sees_org_as_reminder(
        self, promoted, world_reminders, reminders_on, monkeypatch,  # noqa: F811
    ):
        w = world_reminders
        answer = await _needs(promoted, monkeypatch, _member(ME), org=promoted.org_a)
        rows = [i["id"] for i in answer["items"] if i["app"] == "calendar"]
        assert rows == [f"reminders:{w['elsewhere']}"]

    async def test_with_the_flag_off_nothing_shows(
        self, promoted, world_reminders, monkeypatch,  # noqa: F811
    ):
        answer = await _needs(promoted, monkeypatch, _member(ME))
        assert answer["sources"]["reminders"] == "absent"
        assert not [i for i in answer["items"] if i["app"] == "calendar"]


# ── Studio: a share that waits for approval (WS-STU J2b-4a) ─────────────────
#
# The source adds no SQL. It calls `packages.list_approvals`, which reads the
# bound org through `packages_store.list_pending_versions`. This runs the real
# route and store as the app role, on the J2b-1 world (org A has Owen the
# owner and Ada a holder, org B has Zed a holder).

from acb_auth import build_access  # noqa: E402
from acb_common.db import bind_tenant, release_tenant  # noqa: E402

from tests.unit._tenant_ladder import tenant_engine_scope  # noqa: E402
from tests.unit.test_studio_package_approval_routes_r8 import (  # noqa: E402,F401
    ADA,
    OWEN,
    PUBLISHER,
    ZED,
    _ask,
    _decide,
    _live,
    world,
)


class TestTheStudioApprovalSource:
    @staticmethod
    async def _read(org: str, email: str) -> dict:
        user = UserContext(email=email, role=UserRole.EMPLOYEE,
                           access=build_access(list(PUBLISHER)), organization_id=org)
        token = bind_tenant(org)
        try:
            return await shell.shell_needs(limit=50, user=user)
        finally:
            release_tenant(token)

    async def test_the_holder_sees_the_pending_version_and_it_leaves_after_the_move(
        self, world, monkeypatch,  # noqa: F811
    ):
        monkeypatch.setattr(shell, "PROVIDER_TIMEOUT_S", 30.0)
        monkeypatch.setattr(shell, "TOTAL_BUDGET_S", 90.0)
        url = world.p.app_url.render_as_string(hide_password=False)
        async with tenant_engine_scope(url):
            pid = await _live(world.a, OWEN)
            assert (await _ask(world.a, pid, 1))[0] == 202
            want = f"studio-approval:{pid}:1"

            ada = await self._read(world.a, ADA)
            assert ada["sources"]["studio"] == "ok"
            rows = [i for i in ada["items"] if i["app"] == "studio"]
            assert [r["id"] for r in rows] == [want]
            assert rows[0]["kind"] == "approval" and rows[0]["href"] == f"{shell.STUDIO_HREF}?pkg={pid}&v=1"
            assert "manifest" not in rows[0]
            # The owner holds the right here, and still gets no row of their own.
            owen = await self._read(world.a, OWEN)
            assert owen["sources"]["studio"] == "ok"
            assert not [i for i in owen["items"] if i["app"] == "studio"]
            # Org B: the same right, and none of org A's rows.
            zed = await self._read(world.b, ZED)
            assert not [i for i in zed["items"] if i["app"] == "studio"]
            # After the approval the row is gone.
            assert (await _decide("approve", world.a, pid, 1))[0] == 200
            after = await self._read(world.a, ADA)
            assert after["sources"]["studio"] == "ok"
            assert not [i for i in after["items"] if i["app"] == "studio"]


# ── Integrations: a member asks an admin to connect (WS-STU I8b-1b) ─────────
#
# The source adds no SQL. It calls `attention.open_asks`, which opens its own
# `tenant_session(org)`. This seeds each ask through `attention.ask` and
# creates each package through the real route, as the app role with FORCE
# RLS, in two orgs. The world of `test_studio_connection_ask_r8.py` (Owen and
# Ben in org A, Zed in org B, its names and its teardown) is reused through
# the module, so its fixture name does not meet `world` here.

from types import SimpleNamespace  # noqa: E402

from acb_common import get_settings  # noqa: E402
from acb_common.db import tenant_session  # noqa: E402
from gateway.connections import store as conn_store  # noqa: E402
from sqlalchemy import event  # noqa: E402
from sqlalchemy.engine import Engine  # noqa: E402

from tests.unit import test_studio_connection_ask_r8 as cask  # noqa: E402

#: The grants of an admin who may connect for the org.
CONNECT_ADMIN = ("feature:integrations", "integrations:manage")
#: A provider that only org B asks for.
ZONLY = f"mcp:zonly-{cask.TAG}"


@pytest.fixture
def ask_world(promoted, monkeypatch):  # noqa: F811
    """Org A and org B with Studio and the connection gate on, and the askers
    of the ask suite. The teardown removes each ask, package and member row
    of the run, by the names of the ask suite."""
    import acb_llm.key_store as key_store

    p = promoted
    settings = get_settings()
    monkeypatch.setattr(settings, "studio_orgs", "*")
    monkeypatch.setattr(settings, "studio_connection_gate_orgs", f"{p.org_a},{p.org_b}")
    monkeypatch.setattr(settings, "acb_master_key", "r8-master-key-for-the-i8b-blob",
                        raising=False)
    monkeypatch.setattr(key_store, "_store", None)
    monkeypatch.setattr(shell, "PROVIDER_TIMEOUT_S", 30.0)
    monkeypatch.setattr(shell, "TOTAL_BUDGET_S", 90.0)
    with p.admin_engine.begin() as c:
        for email, org in ((cask.OWEN, p.org_a), (cask.BEN, p.org_a), (cask.ZED, p.org_b)):
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', :org)"), {"e": email, "org": org})
    yield SimpleNamespace(p=p, a=p.org_a, b=p.org_b)
    with p.admin_engine.begin() as c:
        c.execute(text(f"DELETE FROM {cask.TABLE} WHERE provider LIKE :p OR member_email LIKE :e"),
                  {"p": f"%{cask.TAG}%", "e": cask._EMAIL_LIKE})
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE slug LIKE :t"), {"t": cask._SLUG_LIKE}).all()]
        for table, col in (("app_audit", "app_id"), ("studio_objects", "package_id"),
                           ("app_versions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": cask._SLUG_LIKE})
        c.execute(text("DELETE FROM integration_connections WHERE provider LIKE :p"),
                  {"p": f"%{cask.TAG}%"})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :e"), {"e": cask._EMAIL_LIKE})


class TestTheConnectionAskSource:
    @staticmethod
    def _go(w, fn):
        return cask._run(w, fn)

    @staticmethod
    async def _needs(org: str, grants: tuple[str, ...] = CONNECT_ADMIN) -> dict:
        user = UserContext(email=f"ivy.{cask.TAG}@i8b.test", role=UserRole.EMPLOYEE,
                           access=build_access(list(grants)), organization_id=org)
        token = bind_tenant(org)
        try:
            return await shell.shell_needs(limit=50, user=user)
        finally:
            release_tenant(token)

    @staticmethod
    def _rows(answer: dict) -> dict[str, str]:
        """The rows of this run, id to detail."""
        return {i["id"]: i["detail"] for i in answer["items"]
                if i["app"] == "integrations" and cask.TAG in i["id"]}

    def _seed(self, w) -> dict[str, str]:
        """Owen and Ben ask for Tally and Owen for Ledger in org A. Zed asks
        for Tally and for a provider of org B only."""
        async def go() -> dict[str, str]:
            pids = {
                "owen": await cask._new(w.a, cask.OWEN, [cask.TALLY, cask.LEDGER]),
                "ben": await cask._new(w.a, cask.BEN, [cask.TALLY]),
                "zed": await cask._new(w.b, cask.ZED, [cask.TALLY, ZONLY]),
            }
            for org, member, provider, pid in (
                (w.a, cask.OWEN, cask.TALLY, pids["owen"]),
                (w.a, cask.BEN, cask.TALLY, pids["ben"]),
                (w.a, cask.OWEN, cask.LEDGER, pids["owen"]),
                (w.b, cask.ZED, cask.TALLY, pids["zed"]),
                (w.b, cask.ZED, ZONLY, pids["zed"]),
            ):
                assert await cask._store_ask(org, member, provider, pid) is True
            return pids
        return self._go(w, go)

    def test_the_holder_gets_one_row_for_each_provider_and_org_b_none_of_org_a(
        self, ask_world,
    ):
        w = ask_world
        self._seed(w)
        a = self._go(w, lambda: self._needs(w.a))
        assert a["sources"]["integrations"] == "ok"
        assert self._rows(a) == {
            f"integrations:ask:{cask.TALLY}": "2 members asked for this connection.",
            f"integrations:ask:{cask.LEDGER}": "1 member asked for this connection.",
        }
        [tally] = [i for i in a["items"] if i["id"] == f"integrations:ask:{cask.TALLY}"]
        assert tally["kind"] == "connection_ask" and tally["act"] is None
        assert tally["href"].startswith("/integrations?add=mcp&name=tally-")
        # No member address reaches the admin.
        assert "@" not in repr([i for i in a["items"] if i["app"] == "integrations"])
        # Org B: its own asks only, and its count holds no asker of org A.
        b = self._go(w, lambda: self._needs(w.b))
        assert b["sources"]["integrations"] == "ok"
        assert self._rows(b) == {
            f"integrations:ask:{cask.TALLY}": "1 member asked for this connection.",
            f"integrations:ask:{ZONLY}": "1 member asked for this connection.",
        }

    def test_a_member_without_the_right_gets_the_source_absent(self, ask_world):
        w = ask_world
        self._seed(w)
        answer = self._go(w, lambda: self._needs(
            w.a, ("feature:integrations", "feature:studio")))
        assert answer["sources"]["integrations"] == "absent"
        assert not self._rows(answer)

    def test_a_connect_removes_the_row_at_the_next_read(self, ask_world):
        w = ask_world
        self._seed(w)

        async def connect() -> None:
            async with tenant_session(w.a) as db:
                await conn_store.save_no_secret(db, w.a, cask.TALLY, cask.APP,
                                                provider_meta={}, connected_by=cask.BEN)
        self._go(w, connect)
        a = self._go(w, lambda: self._needs(w.a))
        assert self._rows(a) == {
            f"integrations:ask:{cask.LEDGER}": "1 member asked for this connection."}
        # The connect in org A clears no ask of org B.
        b = self._go(w, lambda: self._needs(w.b))
        assert f"integrations:ask:{cask.TALLY}" in self._rows(b)

    def test_a_withdraw_by_the_last_asker_removes_the_row(self, ask_world):
        w = ask_world
        pids = self._seed(w)
        # One of two askers withdraws: the row stays, with one asker.
        assert self._go(w, lambda: cask._withdraw(w.a, cask.BEN, pids["ben"], cask.TALLY))[0] == 200
        rows = self._rows(self._go(w, lambda: self._needs(w.a)))
        assert rows[f"integrations:ask:{cask.TALLY}"] == "1 member asked for this connection."
        # The last asker withdraws: the row goes.
        assert self._go(w, lambda: cask._withdraw(w.a, cask.OWEN, pids["owen"], cask.LEDGER))[0] == 200
        rows = self._rows(self._go(w, lambda: self._needs(w.a)))
        assert f"integrations:ask:{cask.LEDGER}" not in rows
        assert f"integrations:ask:{cask.TALLY}" in rows

    @pytest.mark.parametrize("setting", ["studio_orgs", "studio_connection_gate_orgs"])
    def test_with_either_flag_off_the_source_is_absent_and_sends_no_sql(
        self, ask_world, monkeypatch, setting: str,
    ):
        w = ask_world
        self._seed(w)
        monkeypatch.setattr(get_settings(), setting, w.b)
        seen: list[str] = []

        def record(conn, cursor, statement, parameters, context, executemany):
            seen.append(statement)

        event.listen(Engine, "before_cursor_execute", record)
        try:
            answer = self._go(w, lambda: self._needs(w.a))
        finally:
            event.remove(Engine, "before_cursor_execute", record)
        assert answer["sources"]["integrations"] == "absent"
        assert not self._rows(answer)
        assert [s for s in seen if cask.TABLE in s] == []
        # Non-vacuity: org B is still on, and its read sends the statement.
        event.listen(Engine, "before_cursor_execute", record)
        try:
            b = self._go(w, lambda: self._needs(w.b))
        finally:
            event.remove(Engine, "before_cursor_execute", record)
        assert b["sources"]["integrations"] == "ok"
        assert [s for s in seen if cask.TABLE in s]
