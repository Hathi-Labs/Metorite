"""Task 5153 (R8): Done on a thread closes the tasks of that mailbox only.

Follow-up of task 5144 (D-EM-4). A member marks an email thread Done. The
route then calls ``email_link.propagate_thread_done_to_tasks`` with the
mailbox id and the thread id. That function closed EACH open task of the
member's My Tasks whose ``origin.thread_id`` was the thread id, with no
mailbox condition. My Tasks holds the tasks that are only ASSIGNED to the
member, and one Outlook ``conversationId`` can be in two mailboxes. So RITA,
who marks the thread Done in HER mailbox, also closed OWEN's task of the same
thread id in HIS mailbox: a write across mailboxes.

The rule (``routes/tasks/email_link.py``):

* The hop matches a task only when ``origin.account_id`` is the mailbox of
  the Done. It uses the condition of ``items_by_origin(account_id=...)``
  (task 5144): case and outer spaces do not count.
* An empty mailbox id closes nothing. The hop never falls back to the match
  with no mailbox.
* A task whose origin has no ``account_id`` does not close on a bound call.
  Each email capture writes ``account_id`` (``capture_email._route_and_persist``
  and ``_persist_draft``), so this is a conscious choice.

Each test runs as a NON-privileged role on a promoted catalog of its own, so
FORCE RLS binds every read. Mutations this file catches (R7):

* ``mark_done_by_thread`` drops the mailbox condition ->
  ``test_done_in_her_box_leaves_owens_task_open`` and the route tests;
* ``propagate_thread_done_to_tasks`` falls back to no mailbox on an empty id
  -> ``test_an_empty_or_unknown_mailbox_closes_nothing``;
* the condition compares case or spaces ->
  ``test_the_mailbox_id_matches_with_other_case_and_spaces``.

The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass::

    uv run pytest tests/unit/test_thread_done_mailbox_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import access as access_module
from acb_auth.access import invalidate as invalidate_access
from acb_common.db import bind_tenant, release_tenant
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.r8_roles import alter_role
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database
from tests.unit.test_projects_mine_r8 import (
    _DB_GATE,
    _URL,
    _board,
    _drop_database,
    _Seeder,
)

pytestmark = _DB_GATE

_APP_ROLE = "acb_app_t5153"
_APP_PW = "t5153_scratch_pw"
DOMAIN = "done5153.test"
OWEN = f"owen@{DOMAIN}"
RITA = f"rita@{DOMAIN}"
NOW = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


def _box(s: _Seeder, user_id: str) -> str:
    return str(s.one(
        "INSERT INTO email_accounts (user_id, provider, email_address,"
        " credentials_encrypted, initial_sync_done, organization_id)"
        " VALUES (:u, 'microsoft', :a, 'x', true, CAST(:o AS uuid)) RETURNING id",
        u=user_id, a=f"box-{uuid.uuid4().hex[:6]}@{DOMAIN}", o=s.org))


def _mail(s: _Seeder, box: str, thread: str) -> None:
    """One inbound mail of *thread* in *box*, so the route finds the pair."""
    s.one(
        "INSERT INTO email_messages (id, account_id, provider_message_id,"
        " thread_id, folder, from_address, to_addresses, cc_addresses, subject,"
        " body_text, snippet, received_at, organization_id) VALUES"
        " (CAST(:id AS uuid), CAST(:a AS uuid), :pid, :th, 'inbox',"
        " CAST(:fr AS jsonb), '[]'::jsonb,"
        " '[]'::jsonb, 'Quote', 'b', 'b', :at, CAST(:o AS uuid))"
        " RETURNING id",
        id=str(uuid.uuid4()), a=box, pid=f"p5153-{uuid.uuid4().hex[:8]}",
        th=thread, fr=json.dumps({"name": "Them", "email": "them@x.test"}),
        at=NOW, o=s.org)


@pytest.fixture(scope="module")
def world():
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_t5153"
    _clone_promoted_database(admin_url, dedicated)
    ded = admin_url.set(database=dedicated)
    eng = create_engine(ded, future=True)
    try:
        with create_engine(ded, isolation_level="AUTOCOMMIT").connect() as c:
            c.execute(text(
                f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE "
                f"rolname='{_APP_ROLE}') THEN CREATE ROLE {_APP_ROLE} LOGIN; "
                f"END IF; END $$;"))
            alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
            c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
            c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
            c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                           f"IN SCHEMA public TO {_APP_ROLE}"))
            c.execute(text("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public "
                           f"TO {_APP_ROLE}"))
            # The role has no BYPASSRLS, so FORCE RLS binds every read below.
            assert c.execute(text(
                "SELECT rolbypassrls FROM pg_roles WHERE rolname = :r"),
                {"r": _APP_ROLE}).scalar_one() is False

        org = str(uuid.uuid4())
        with eng.begin() as c:
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, 't5153', 't5153')"), {"id": org})
        s = _Seeder(eng, org, "t5153")
        for who in (OWEN, RITA):
            s.member(who, ["feature:projects", "feature:tasks", "feature:email"])
        owen_box = _box(s, OWEN)
        rita_box = _box(s, RITA)
        team = _board(s, "Team", by=OWEN, grant_to="org")
        yield SimpleNamespace(
            admin=eng, org=org, s=s, team=team, owen_box=owen_box,
            rita_box=rita_box,
            app_dsn=ded.set(username=_APP_ROLE, password=_APP_PW)
            .render_as_string(hide_password=False))
    finally:
        # A failed seed drops the database too.
        eng.dispose()
        _drop_database(admin_url, dedicated)


@pytest.fixture
def armed(monkeypatch, world):
    monkeypatch.setattr(access_module, "_tables_missing", False)

    from gateway.routes.projects import personal

    async def no_emit(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(personal, "emit", no_emit)
    invalidate_access()
    try:
        yield world
    finally:
        invalidate_access()


def _thread() -> str:
    """A thread id of its own for each test, as one ``conversationId``."""
    return f"conv-5153-{uuid.uuid4().hex[:8]}"


def _task(w, *, by: str, assignees: tuple[str, ...], origin: dict) -> str:
    tid = w.s.task(f"t5153 {uuid.uuid4().hex[:6]}", w.team.id, w.team.todo,
                   by=by, assignee=assignees[0])
    for other in assignees[1:]:
        w.s.assign(tid, other, by=by)
    w.s.one("UPDATE pm_tasks SET origin = CAST(:o AS jsonb)"
            " WHERE id = CAST(:t AS uuid) RETURNING id",
            o=json.dumps(origin), t=tid)
    return tid


def _origin(box: str | None, thread: str | None) -> dict:
    origin: dict[str, Any] = {"kind": "email", "email_id": str(uuid.uuid4()),
                              "commitment": True}
    if box is not None:
        origin["account_id"] = box
    if thread is not None:
        origin["thread_id"] = thread
    return origin


def _owens_task(w, thread: str) -> str:
    """A task of OWEN's mailbox, shared: it is assigned to RITA too."""
    return _task(w, by=OWEN, assignees=(OWEN, RITA),
                 origin=_origin(w.owen_box, thread))


def _ritas_task(w, thread: str) -> str:
    """A task of RITA's own mailbox."""
    return _task(w, by=RITA, assignees=(RITA,),
                 origin=_origin(w.rita_box, thread))


def _state(w, task_id: str) -> SimpleNamespace:
    with w.admin.connect() as c:
        row = c.execute(text(
            "SELECT s.category, t.completed_at FROM pm_tasks t"
            " JOIN pm_task_statuses s ON s.id = t.status_id"
            " WHERE t.id = CAST(:t AS uuid)"), {"t": task_id}).one()
        closes = c.execute(text(
            "SELECT count(*) FROM pm_activities WHERE task_id = CAST(:t AS uuid)"
            " AND type = 'status_change'"), {"t": task_id}).scalar_one()
        overlays = c.execute(text(
            "SELECT count(*) FROM pm_task_personal WHERE task_id = CAST(:t AS uuid)"
            " AND disposition = 'DONE'"), {"t": task_id}).scalar_one()
    return SimpleNamespace(category=row.category, completed_at=row.completed_at,
                           closes=closes, overlays=overlays)


def _open(w, task_id: str) -> None:
    got = _state(w, task_id)
    assert got.category == "todo", got
    assert got.completed_at is None, got
    assert got.closes == 0, got
    assert got.overlays == 0, got


def _closed(w, task_id: str) -> None:
    got = _state(w, task_id)
    assert got.category == "done", got
    assert got.completed_at is not None, got
    assert got.closes == 1, got


async def _hop(w, who: str, box: str | None, thread: str) -> list[str]:
    """``propagate_thread_done_to_tasks`` in one session of the app role."""
    from acb_common.db import tenant_session
    from gateway.routes.tasks.email_link import propagate_thread_done_to_tasks

    async def _go() -> list[str]:
        async with tenant_session(w.org) as db:
            return await propagate_thread_done_to_tasks(db, who, box, thread)

    async with tenant_engine_scope(w.app_dsn):
        return await asyncio.create_task(_go())


async def _route(w, monkeypatch, who: str, box: str, thread: str, *,
                 marked: bool, jobs: Any = None) -> dict:
    """``POST /email/reply-zero/resolve`` with ``done``, as *who*. *marked*
    turns on ``EMAIL_MARK_DONE_ORGS`` (``mark_done.resolve_marked``)."""
    from acb_auth import build_access
    from acb_auth.roles import UserContext, UserRole
    from acb_common import get_settings
    from fastapi import BackgroundTasks
    from gateway.routes.email.automation import replyzero

    monkeypatch.setattr(get_settings(), "email_mark_done_orgs",
                        w.org if marked else "")
    user = UserContext(email=who, role=UserRole.EMPLOYEE, organization_id=w.org,
                       access=build_access(["feature:email"]))

    async def _go() -> dict:
        # The jobs talk to the provider. They do not run here.
        return await replyzero.resolve_thread(
            replyzero.ThreadResolveRequest(
                account_id=box, thread_id=thread, done=True),
            BackgroundTasks() if jobs is None else jobs, user=user)

    token = bind_tenant(w.org)
    try:
        async with tenant_engine_scope(w.app_dsn):
            return await asyncio.create_task(_go())
    finally:
        release_tenant(token)


class TestTheHopClosesTheTasksOfItsMailboxOnly:
    async def test_done_in_her_box_leaves_owens_task_open(self, armed):
        """One thread id is in both mailboxes. RITA's Done in HER mailbox
        closes her own task and leaves OWEN's shared task open."""
        w = armed
        thread = _thread()
        owens = _owens_task(w, thread)
        ritas = _ritas_task(w, thread)

        closed = await _hop(w, RITA, w.rita_box, thread)

        assert closed == [ritas]
        _open(w, owens)
        _closed(w, ritas)

    async def test_done_in_owens_box_closes_his_task(self, armed):
        w = armed
        thread = _thread()
        owens = _owens_task(w, thread)
        ritas = _ritas_task(w, thread)

        assert await _hop(w, OWEN, w.owen_box, thread) == [owens]
        _closed(w, owens)
        _open(w, ritas)

    async def test_the_mailbox_id_matches_with_other_case_and_spaces(self, armed):
        w = armed
        thread = _thread()
        ritas = _ritas_task(w, thread)

        assert await _hop(w, RITA, f"  {w.rita_box.upper()} ", thread) == [ritas]
        _closed(w, ritas)

    @pytest.mark.parametrize("box", ["", "   ", None, "unknown"])
    async def test_an_empty_or_unknown_mailbox_closes_nothing(self, armed, box):
        """The hop fails closed. It never takes the match with no mailbox."""
        w = armed
        thread = _thread()
        owens = _owens_task(w, thread)
        ritas = _ritas_task(w, thread)
        if box == "unknown":
            box = str(uuid.uuid4())

        assert await _hop(w, RITA, box, thread) == []
        _open(w, owens)
        _open(w, ritas)

    async def test_a_task_with_no_mailbox_in_its_origin_stays_open(self, armed):
        """A conscious choice: each email capture writes ``account_id``."""
        w = armed
        thread = _thread()
        bare = _task(w, by=RITA, assignees=(RITA,), origin=_origin(None, thread))

        assert await _hop(w, RITA, w.rita_box, thread) == []
        _open(w, bare)

    async def test_a_task_with_no_thread_stays_open(self, armed):
        w = armed
        thread = _thread()
        no_thread = _task(w, by=RITA, assignees=(RITA,),
                          origin=_origin(w.rita_box, None))
        ritas = _ritas_task(w, thread)

        assert await _hop(w, RITA, w.rita_box, thread) == [ritas]
        _open(w, no_thread)
        assert await _hop(w, RITA, w.rita_box, "") == []
        _open(w, no_thread)

    async def test_a_second_done_closes_nothing_more(self, armed):
        """Idempotent: a closed task is not in My Tasks any more."""
        w = armed
        thread = _thread()
        ritas = _ritas_task(w, thread)

        assert await _hop(w, RITA, w.rita_box, thread) == [ritas]
        assert await _hop(w, RITA, w.rita_box, thread) == []
        _closed(w, ritas)


class TestTheRouteBindsTheMailboxOfTheDone:
    """The real ``resolve_thread``, with and without ``EMAIL_MARK_DONE_ORGS``."""

    @pytest.mark.parametrize("marked", [False, True])
    async def test_rita_marks_her_thread_done(self, armed, monkeypatch, marked):
        w = armed
        thread = _thread()
        _mail(w.s, w.owen_box, thread)
        _mail(w.s, w.rita_box, thread)
        owens = _owens_task(w, thread)
        ritas = _ritas_task(w, thread)

        got = await _route(w, monkeypatch, RITA, w.rita_box, thread,
                           marked=marked)

        assert got["ok"] is True and got["done"] is True
        _open(w, owens)
        _closed(w, ritas)

    @pytest.mark.parametrize("marked", [False, True])
    async def test_owen_marks_his_thread_done(self, armed, monkeypatch, marked):
        w = armed
        thread = _thread()
        _mail(w.s, w.owen_box, thread)
        _mail(w.s, w.rita_box, thread)
        owens = _owens_task(w, thread)
        ritas = _ritas_task(w, thread)

        got = await _route(w, monkeypatch, OWEN, w.owen_box, thread,
                           marked=marked)

        assert got["ok"] is True and got["done"] is True
        _closed(w, owens)
        _open(w, ritas)


class TestTheCloseOfALinkedTaskStartsNoSecondLabelJob:
    """Task 6520. ``mark_done_by_thread`` drops the label step of the hop, so
    these tests show that nothing is lost."""

    LEFT = "projects.thread_label_step_left_to_caller"

    @pytest.mark.parametrize("marked", [False, True])
    async def test_the_resolve_route_starts_one_label_job(
            self, armed, monkeypatch, marked):
        """The route wrote DONE before the hop, so the hop finds nothing to
        mark. The route has the one label job of the thread."""
        import structlog
        from fastapi import BackgroundTasks
        from gateway.routes.email.automation import mark_done, replyzero

        w = armed
        thread, jobs = _thread(), BackgroundTasks()
        _mail(w.s, w.rita_box, thread)
        ritas = _ritas_task(w, thread)
        with structlog.testing.capture_logs() as caps:
            await _route(w, monkeypatch, RITA, w.rita_box, thread,
                         marked=marked, jobs=jobs)
        _closed(w, ritas)
        [job] = jobs.tasks
        assert job.func is (
            mark_done.push_labels if marked else replyzero._reconcile_labels_bg)
        assert job.args[:2] == (w.rita_box, thread)
        assert [c for c in caps if c["event"] == self.LEFT] == []

    async def test_a_hop_before_the_done_of_its_caller_says_so(self, armed):
        """No caller has this order today. The hop then marks the thread, and
        the lens leaves the labels to the caller, with a line in the log. The
        second task of the thread finds DONE."""
        import structlog

        w = armed
        thread = _thread()
        _mail(w.s, w.rita_box, thread)
        tasks = {_ritas_task(w, thread), _ritas_task(w, thread)}
        with structlog.testing.capture_logs() as caps:
            assert set(await _hop(w, RITA, w.rita_box, thread)) == tasks
        for task in tasks:
            _closed(w, task)
        with w.admin.connect() as c:
            assert c.execute(text(
                "SELECT status, reason FROM email_thread_status WHERE "
                "account_id = CAST(:a AS uuid) AND thread_id = :t"),
                {"a": w.rita_box, "t": thread}).one() == (
                    "DONE", "Task completed")
        [line] = [c for c in caps if c["event"] == self.LEFT]
        assert line["account_id"] == w.rita_box
