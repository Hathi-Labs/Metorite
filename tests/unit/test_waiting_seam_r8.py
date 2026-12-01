"""WS-AP AP-1a: the read seam of "Waiting" on a real database (R8).

Spec: ``project-docs/specs/waiting_on_me.md`` §7.3, §4.4 (V1, V2, V3 and V6)
and the row AP-1 of §8.

The real ``/shell`` router runs as the non-privileged role of the phase-4
rehearsal, on a database with the whole ladder and two organizations. Each
provider calls its app's own read, so each case seeds the app's own store:
``pm_decisions``, ``chat_pending_ask``, a Studio app request and
``pending_actions``.

* V1: two members of one org each see their own rows, and the count holds
  the caller's rows only.
* V2: no row for a task that the reader cannot open.
* V3: two orgs, and no row crosses. The org B rows name the SAME address as
  the org A member.
* The flag ``WAITING_ORGS`` (default empty): off, both routes answer 404.
* A provider that raises reads ``failed``, never empty.
* A member who is not an admin gets no ``held_write`` row.
* A ``chat_ask`` row holds no question text.
* AP-1c, the kind ``person_ask`` (``TestThePersonAsk``): an open person ask
  lists once, for its addressee only, as ``person_ask`` and never as
  ``decision``. The asker and another member get no row, no count and no
  question text. No row for a task the addressee cannot open, no row that
  crosses two orgs, and no row for an answered, withdrawn or expired ask.
* AP-1b, the kinds ``agent_question`` and ``archive_request``
  (``TestTheAgentQuestion``): each awaiting run lists once, for its one
  addressee. Its mutations MD1, MD1b, MD2, MD2F and MD3 are in the class.

**Mutations this suite catches.** Commit first, and restore with
``git checkout -- <file>``.

* M1. ``waiting_allowed``: answer True always.
* M2. ``_held_writes``: register the provider with ``admin=False``.
* M3. ``_chat_asks``: read a ``None`` answer of ``_my_waiting_asks`` as an
  empty list. (The ``actor_email == me`` check is defence in depth: the read
  already filters on the member, so no case here can see it go.)
* M4. ``_chat_asks``: use the question text as the title.
* M5. ``_caller``: drop the agent check.
* M6. ``decisions._SOURCE_FILTERS``: make ``"not_person"`` the empty
  filter, so a person ask lists as ``decision`` too.
* M7. ``decisions._open_for_decider``: read ``lower(d.asked_by) = :me`` in
  place of the decider, so the asker gets the row.
* M8. ``decisions._open_for_decider``: drop ``AND d.closed_at IS NULL``.
* M9. ``decisions._open_for_decider``: keep every row, with no
  ``deliverable`` check.
* M10. ``decisions._open_for_decider``: set ``more`` from ``len(keep)``,
  the rows after the drop, in place of the rows read.
* M11. ``decisions._open_for_decider``: read ``LIMIT :lim`` with
  ``LIST_LIMIT`` and set ``more`` at ``>= LIST_LIMIT``, so exactly the
  limit reads as a cut.

Run::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_waiting_seam_r8.py -v -rs
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.shell", reason="gateway not installed")

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

#: Every bound on a wait. Broken code goes red and never hangs.
_WAIT = 60

ONE = "one@waiting-r8.test"
TWO = "two@waiting-r8.test"
ADMIN = "admin@waiting-r8.test"
ASKER = "asker@waiting-r8.test"
BEE = "bee@waiting-r8-b.test"

#: Text that a model wrote. No answer may hold it.
SECRET = "Model text that must not show"

YES_NO = [{"key": "yes", "label": "Yes"}, {"key": "no", "label": "No"}]
FEATURES = ("feature:projects", "feature:chat", "feature:approvals")
STUDIO_PKG = "11111111-2222-4333-8444-555555555555"


# ── The helpers ─────────────────────────────────────────────────────────────


def _principal(email: str, org: str, *, admin: bool = False, agent: Any = None,
               features: tuple[str, ...] = FEATURES) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    perms = [*features, *(["admin:members:read"] if admin else [])]
    return UserContext(email=email, role=UserRole.EMPLOYEE, access=build_access(perms),
                       organization_id=org, agent=agent)


def _app(users: dict[str, Any]) -> Any:
    """The real ``/shell`` router. The caller is the principal that the test
    header names, and the override binds the tenant from it. The tenant never
    comes from the request."""
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant
    from fastapi import FastAPI
    from gateway.routes.shell import router

    async def _caller(request: Request) -> Any:
        user = users[request.headers["x-test-as"]]
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = _caller
    return app


class _Client:
    def __init__(self, client: httpx.AsyncClient, users: dict[str, Any]) -> None:
        self.client = client
        self.users = users

    async def __call__(self, user: Any, path: str) -> httpx.Response:
        key = str(id(user))
        self.users[key] = user
        return await asyncio.wait_for(
            self.client.get(path, headers={"x-test-as": key}), _WAIT)

    async def waiting(self, user: Any) -> dict[str, Any]:
        got = await self(user, "/shell/waiting?direction=for_you")
        assert got.status_code == 200, got.text
        return got.json()

    async def total(self, user: Any) -> dict[str, Any]:
        got = await self(user, "/shell/waiting/count")
        assert got.status_code == 200, got.text
        return got.json()


@contextlib.asynccontextmanager
async def _session(p: Any):
    from acb_common.db import clear_tenant, release_tenant

    users: dict[str, Any] = {}
    scope = clear_tenant()
    try:
        async with (
            tenant_engine_scope(p.app_url.render_as_string(hide_password=False)),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=_app(users)),
                              base_url="http://shell.test") as client,
        ):
            yield _Client(client, users)
    finally:
        release_tenant(scope)


@contextlib.contextmanager
def _bound(org: str) -> Iterator[None]:
    from acb_common.db import bind_tenant, release_tenant

    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


def _seed_member(p: Any, org: str, email: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) "
            "ON CONFLICT DO NOTHING"), {"e": email, "o": org})


def _seed_task(p: Any, org: str, creator: str, *, grants: tuple[str, ...] = ()) -> str:
    project, status, task = (str(uuid.uuid4()) for _ in range(3))
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses) "
            "VALUES (:id, :o, 'waiting', :e, true)"), {"id": project, "o": org, "e": creator})
        for who in grants:
            c.execute(text(
                "INSERT INTO pm_project_grants (organization_id, project_id, subject, "
                "created_by) VALUES (:o, :p, :s, :e)"),
                {"o": org, "p": project, "s": who, "e": creator})
        c.execute(text(
            "INSERT INTO pm_task_statuses (id, organization_id, project_id, name, category, "
            "position) VALUES (:id, :o, :p, 'To do', 'todo', 10)"),
            {"id": status, "o": org, "p": project})
        c.execute(text(
            "INSERT INTO pm_tasks (id, organization_id, project_id, root_project_id, "
            "task_number, status_id, title, created_by) "
            "VALUES (:id, :o, :p, :p, 1, :s, 'Fix the extruder', :e)"),
            {"id": task, "o": org, "p": project, "s": status, "e": creator})
    return task


def _decision(p: Any, org: str, task: str, decider: str, question: str) -> str:
    """A decision row, written past the service guards on purpose: V2 needs a
    row for a decider who cannot open the task, which the ask refuses."""
    did = str(uuid.uuid4())
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_decisions (organization_id, id, subject_id, decider, options, "
            "question, asked_by, source) VALUES (CAST(:o AS uuid), CAST(:i AS uuid), "
            "CAST(:t AS uuid), :d, CAST(:opts AS jsonb), :q, 'system:align', 'align')"),
            {"o": org, "i": did, "t": task, "d": decider, "opts": json.dumps(YES_NO),
             "q": question})
    return did


def _person_ask(p: Any, org: str, task: str, addressee: str, question: str, *,
                asker: str = ASKER, state: str = "open", older: bool = False) -> str:
    """A person ask (source ``person``), written past the service guards on
    purpose: V2 needs a row for an addressee who cannot open the task.
    ``state`` is ``open``, ``answered``, ``withdrawn`` or ``expired``."""
    did = str(uuid.uuid4())
    opts = [{"key": "reply", "label": "Reply"}, {"key": "not_me", "label": "Not me"}]
    extra_cols, extra_vals = "", ""
    times = "now(), now() + interval '14 days'"
    if older:
        times = "now() - interval '1 hour', now() + interval '14 days'"
    if state == "answered":
        extra_cols = ", answered_by, answer_key, answer_reason, answered_at"
        extra_vals = ", :d, 'reply', 'Done', now()"
    elif state == "withdrawn":
        extra_cols, extra_vals = ", closed_at, closed_reason", ", now(), 'withdrawn'"
    elif state == "expired":
        times = "now() - interval '2 days', now() - interval '1 day'"
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_decisions (organization_id, id, subject_id, decider, options, "
            f"question, asked_by, source, created_at, expires_at{extra_cols}) "
            "VALUES (CAST(:o AS uuid), CAST(:i AS uuid), CAST(:t AS uuid), :d, "
            f"CAST(:opts AS jsonb), :q, :a, 'person', {times}{extra_vals})"),
            {"o": org, "i": did, "t": task, "d": addressee, "opts": json.dumps(opts),
             "q": question, "a": asker})
    return did


def _chat_ask(p: Any, org: str, actor: str) -> str:
    """One waiting chat card in a thread with no chat row. The room layer
    treats such a thread as the caller's own."""
    thread = f"th-{uuid.uuid4().hex[:12]}"
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO chat_pending_ask (organization_id, request_id, thread_id, "
            "actor_email, agent_name, kind, question) VALUES (CAST(:o AS uuid), :r, :t, "
            ":a, 'mira', 'ask_user', :q)"),
            {"o": org, "r": uuid.uuid4().hex, "t": thread, "a": actor, "q": SECRET})
    return thread


def _held_write(org: str, tag: str) -> str:
    from action_broker import AuthorityTier, enqueue, propose

    proposal = propose("agent:email-assistant", "crm.zoho_update", f"lead:{tag}",
                       {"args": {}}, authority=AuthorityTier.SUGGEST)
    with _bound(org):
        row_id = enqueue(proposal)
    assert row_id == str(proposal.id), "the enqueue wrote nothing"
    return row_id


async def _app_request(org: str, member: str) -> str:
    """One Studio app request, through the store's own open."""
    from acb_common.db import tenant_session
    from gateway import app_requests

    call = {"method": "POST", "template": "/studio/packages/{package}/actions/{action}",
            "path": f"/studio/packages/{STUDIO_PKG}/actions/approve_order",
            "query": [], "body": {"order": "PO-7"}, "if_match": None}
    with _bound(org):
        async with tenant_session(org) as db:
            opened = await app_requests.open_request(
                db, org=org, member=member, source="studio", app="studio",
                subject=STUDIO_PKG, op="approve_order", cls="C", call=call,
                idempotency_key=uuid.uuid4().hex, connection_id=None,
                via="studio:approve-order", title="Approve an order.", app_name="Orders")
    return opened.request_id


def _ids(answer: dict[str, Any], kind: str | None = None) -> set[str]:
    return {i["id"] for i in answer["items"] if kind is None or i["kind"] == kind}


# ── The world ───────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    p = promoted
    for email in (ONE, TWO, ADMIN, ASKER):
        _seed_member(p, p.org_a, email)
    with p.admin_engine.begin() as c:
        # Migration 222 grants the room check to `acb_app` only. The rehearsal
        # role has a suite-private name, so it gets the same grant here.
        c.execute(text(
            f"GRANT EXECUTE ON FUNCTION public.chat_session_exists(text) TO {_APP_ROLE}"))
    ns = SimpleNamespace(p=p)
    ns.task = _seed_task(p, p.org_a, ASKER, grants=(ASKER, ONE, TWO))
    ns.hidden = _seed_task(p, p.org_a, ASKER, grants=(ASKER,))
    _seed_member(p, p.org_b, BEE)
    ns.task_b = _seed_task(p, p.org_b, BEE, grants=(BEE, ONE))
    ns.one = _principal(ONE, p.org_a)
    ns.two = _principal(TWO, p.org_a)
    ns.admin = _principal(ADMIN, p.org_a, admin=True)
    # Org B: a member and admin of its own, and a session with the SAME
    # address as member one.
    ns.bee = _principal(BEE, p.org_b, admin=True)
    ns.one_b = _principal(ONE, p.org_b)
    ns.agent = _principal(ONE, p.org_a, agent=SimpleNamespace(connection_id="c"))
    return ns


@pytest.fixture
def w(world, app_engine, monkeypatch):  # noqa: F811
    """Every flag on, the sync sessions as the app role, and no row left from
    the last test."""
    from acb_common import get_settings
    from acb_graph import db as graph_db

    settings = get_settings()
    for name, value in (("waiting_orgs", "*"), ("decisions_orgs", "*"),
                        ("app_requests_orgs", "*"), ("chat_durable_asks", True),
                        ("agent_access_enabled", True), ("agent_runs_enabled", True),
                        ("agent_questions_orgs", "")):
        monkeypatch.setattr(settings, name, value)
    factory = sessionmaker(bind=app_engine, expire_on_commit=False, future=True)
    monkeypatch.setattr(graph_db, "_session_factory", lambda: factory)
    with world.p.admin_engine.begin() as c:
        for table in ("pm_decisions", "chat_pending_ask", "pending_actions", "pm_agent_runs"):
            c.execute(text(f"DELETE FROM {table}"))
    return world


# ── The cases ───────────────────────────────────────────────────────────────


class TestTheWaitingSeam:
    async def test_the_route_runs_as_a_role_that_cannot_bypass_rls(self, w, app_engine):  # noqa: F811
        with app_engine.connect() as c:
            role = c.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles "
                "WHERE rolname = current_user")).first()
        assert role is not None and not role[0] and not role[1]

    async def test_v1_each_member_sees_only_their_own_rows(self, w):
        p = w.p
        d_one = _decision(p, p.org_a, w.task, ONE, "Ship it today?")
        d_two = _decision(p, p.org_a, w.task, TWO, "Ship it tomorrow?")
        c_one = _chat_ask(p, p.org_a, ONE)
        c_two = _chat_ask(p, p.org_a, TWO)
        async with _session(p) as call:
            r_one = await _app_request(p.org_a, ONE)
            r_two = await _app_request(p.org_a, TWO)
            one = await call.waiting(w.one)
            two = await call.waiting(w.two)
            one_total = await call.total(w.one)
        mine = {f"decision:{d_one}", f"chat_ask:{c_one}", f"app_request:{r_one}"}
        theirs = {f"decision:{d_two}", f"chat_ask:{c_two}", f"app_request:{r_two}"}
        assert one["sources"] == {"decision": "ok", "person_ask": "ok",
                                  "agent_question": "ok", "archive_request": "ok",
                                  "chat_ask": "ok", "app_request": "ok",
                                  "held_write": "absent"}
        assert _ids(one) == mine
        assert _ids(two) == theirs
        # The count holds the caller's rows only.
        assert one_total["count"] == 3
        assert one_total["sources"] == one["sources"]
        # Each row has the shape of §8 AP-1, and each act is a link.
        for row in one["items"]:
            assert set(row) == {"id", "kind", "title", "waiter", "href", "since", "acts"}
            assert row["since"] and row["title"] and row["waiter"]
            assert row["acts"] and all(a["way"] == "open" and a["href"] for a in row["acts"])
        by_kind = {r["kind"]: r for r in one["items"]}
        assert by_kind["decision"]["title"] == "Ship it today?"
        assert by_kind["decision"]["href"] == f"/projects?task={w.task}"
        assert by_kind["app_request"]["title"] == "Approve an order."
        assert by_kind["app_request"]["waiter"] == "Studio"

    async def test_a_chat_ask_row_holds_no_question_text(self, w):
        p = w.p
        _chat_ask(p, p.org_a, ONE)
        async with _session(p) as call:
            answer = await call(w.one, "/shell/waiting")
        assert answer.status_code == 200
        assert SECRET not in answer.text
        (row,) = [r for r in answer.json()["items"] if r["kind"] == "chat_ask"]
        assert row["title"] == "An agent asked you a question in a chat"
        assert row["waiter"] == "mira"

    async def test_v2_no_row_for_a_task_the_reader_cannot_open(self, w):
        p = w.p
        seen = _decision(p, p.org_a, w.task, ONE, "Can open")
        hidden = _decision(p, p.org_a, w.hidden, ONE, "Cannot open")
        async with _session(p) as call:
            answer = await call.waiting(w.one)
            total = await call.total(w.one)
        assert _ids(answer, "decision") == {f"decision:{seen}"}
        assert f"decision:{hidden}" not in _ids(answer)
        assert "Cannot open" not in json.dumps(answer)
        assert total["count"] == 1

    async def test_v3_no_row_crosses_two_orgs(self, w):
        p = w.p
        a_decision = _decision(p, p.org_a, w.task, ONE, "Org A")
        a_chat = _chat_ask(p, p.org_a, ONE)
        a_write = _held_write(p.org_a, "a")
        # Org B rows that name the SAME address as member one of org A.
        b_same = {f"decision:{_decision(p, p.org_b, w.task_b, ONE, 'Org B same')}",
                  f"chat_ask:{_chat_ask(p, p.org_b, ONE)}"}
        # Org B rows of its own member, so the negative case is not empty.
        b_own = {f"decision:{_decision(p, p.org_b, w.task_b, BEE, 'Org B own')}",
                 f"chat_ask:{_chat_ask(p, p.org_b, BEE)}",
                 f"held_write:{_held_write(p.org_b, 'b')}"}
        async with _session(p) as call:
            a_request = await _app_request(p.org_a, ONE)
            b_same.add(f"app_request:{await _app_request(p.org_b, ONE)}")
            b_own.add(f"app_request:{await _app_request(p.org_b, BEE)}")
            in_a = await call.waiting(w.one)
            admin_a = await call.waiting(w.admin)
            in_b = await call.waiting(w.bee)
            one_in_b = await call.waiting(w.one_b)
        mine_a = {f"decision:{a_decision}", f"chat_ask:{a_chat}", f"app_request:{a_request}"}
        assert _ids(in_a) == mine_a
        assert _ids(admin_a, "held_write") == {f"held_write:{a_write}"}
        assert _ids(in_b) == b_own
        # The same address in an org B session reads org B rows only.
        assert not _ids(one_in_b) & (mine_a | {f"held_write:{a_write}"} | b_own)
        assert "Org A" not in json.dumps(in_b) + json.dumps(one_in_b)

    async def test_a_member_who_is_not_an_admin_gets_no_held_write(self, w):
        p = w.p
        row = _held_write(p.org_a, "admin-only")
        async with _session(p) as call:
            member = await call.waiting(w.one)
            member_total = await call.total(w.one)
            admin = await call.waiting(w.admin)
        assert member["sources"]["held_write"] == "absent"
        assert not _ids(member, "held_write")
        assert member_total["count"] == 0
        assert admin["sources"]["held_write"] == "ok"
        (got,) = [r for r in admin["items"] if r["kind"] == "held_write"]
        assert got["id"] == f"held_write:{row}"
        assert got["href"] == f"/approvals?action={row}"
        assert got["title"] == "Change a record in Zoho CRM"
        assert [a["class"] for a in got["acts"]] == ["C"]

    async def test_with_the_flag_off_both_routes_answer_404(self, w, monkeypatch):
        from acb_common import get_settings

        p = w.p
        _decision(p, p.org_a, w.task, ONE, "Hidden by the flag")
        async with _session(p) as call:
            for raw in ("", p.org_b):
                monkeypatch.setattr(get_settings(), "waiting_orgs", raw)
                for path in ("/shell/waiting", "/shell/waiting/count"):
                    got = await call(w.one, path)
                    assert got.status_code == 404, (raw, path)
                    assert "Hidden by the flag" not in got.text
                assert (await call(w.one, "/shell/waiting?direction=on_others")).status_code == 404, raw
            monkeypatch.setattr(get_settings(), "waiting_orgs", p.org_a.upper())
            assert (await call(w.one, "/shell/waiting")).status_code == 200

    async def test_a_signed_agent_and_another_direction_are_refused(self, w):
        async with _session(w.p) as call:
            for path in ("/shell/waiting", "/shell/waiting/count"):
                assert (await call(w.agent, path)).status_code == 404, path
            assert (await call(w.one, "/shell/waiting?direction=on_others")).status_code == 422

    async def test_a_provider_that_fails_reads_failed_never_empty(self, w, monkeypatch):
        from gateway.routes import chat
        from gateway.routes.projects import decisions

        p = w.p
        _decision(p, p.org_a, w.task, ONE, "Kept")
        _chat_ask(p, p.org_a, ONE)

        async def _broken_asks(org: str, me: str) -> None:
            return None  # the read's own answer for a database error

        async def _broken_list(*_a: Any, **_kw: Any) -> dict[str, Any]:
            raise RuntimeError("the decisions read failed")

        monkeypatch.setattr(chat, "_my_waiting_asks", _broken_asks)
        async with _session(p) as call:
            answer = await call.waiting(w.one)
            assert answer["sources"]["chat_ask"] == "failed"
            assert answer["sources"]["decision"] == "ok"
            assert "chat_ask" not in answer["totals"]
            monkeypatch.setattr(decisions, "open_decisions", _broken_list)
            answer = await call.waiting(w.one)
            total = await call.total(w.one)
        # D6: the read raises, so both kinds of it read failed, never empty.
        for kind in ("decision", "person_ask"):
            assert answer["sources"][kind] == "failed", kind
            assert not _ids(answer, kind)
            assert total["sources"][kind] == "failed", kind

    async def test_a_flag_that_is_off_reads_absent(self, w, monkeypatch):
        from acb_common import get_settings

        settings = get_settings()
        for name, value in (("decisions_orgs", ""), ("app_requests_orgs", ""),
                            ("chat_durable_asks", False), ("agent_runs_enabled", False)):
            monkeypatch.setattr(settings, name, value)
        async with _session(w.p) as call:
            answer = await call.waiting(w.one)
        assert answer["sources"] == {"decision": "absent", "person_ask": "absent",
                                     "agent_question": "absent",
                                     "archive_request": "absent",
                                     "chat_ask": "absent", "app_request": "absent",
                                     "held_write": "absent"}
        assert answer["items"] == []


class TestThePersonAsk:
    """AP-1c: the addressee half of the kind ``person_ask``."""

    async def test_d1_a_person_ask_lists_once_as_person_ask(self, w):
        p = w.p
        ask = _person_ask(p, p.org_a, w.task, ONE, "Which supplier do we use?")
        align = _decision(p, p.org_a, w.task, ONE, "Align question")
        async with _session(p) as call:
            one = await call.waiting(w.one)
            total = await call.total(w.one)
        assert _ids(one, "person_ask") == {f"person_ask:{ask}"}
        # Never as a decision. An align (or auto) decision stays a decision.
        assert _ids(one, "decision") == {f"decision:{align}"}
        assert f"decision:{ask}" not in _ids(one)
        (row,) = [r for r in one["items"] if r["kind"] == "person_ask"]
        assert set(row) == {"id", "kind", "title", "waiter", "href", "since", "acts"}
        assert row["title"] == "Which supplier do we use?"
        # The asker's directory name (``_seed_member`` sets it to the address).
        assert row["waiter"] == ASKER
        assert row["href"] == f"/projects?task={w.task}"
        assert row["since"]
        assert [(a["id"], a["label"], a["way"], a["href"]) for a in row["acts"]] == [
            ("answer", "Answer", "open", f"/projects?task={w.task}")]
        assert "due_at" not in row
        # D2: the addressee's count holds the ask once.
        assert total["count"] == 2
        assert total["sources"]["person_ask"] == "ok"

    async def test_d1_an_auto_decision_stays_a_decision(self, w):
        p = w.p
        did = str(uuid.uuid4())
        with p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO pm_decisions (organization_id, id, subject_id, decider, options, "
                "question, asked_by, source) VALUES (CAST(:o AS uuid), CAST(:i AS uuid), "
                "CAST(:t AS uuid), :d, CAST(:opts AS jsonb), 'Auto?', 'system:auto', 'auto')"),
                {"o": p.org_a, "i": did, "t": w.task, "d": ONE, "opts": json.dumps(YES_NO)})
        async with _session(p) as call:
            one = await call.waiting(w.one)
        assert _ids(one, "decision") == {f"decision:{did}"}
        assert not _ids(one, "person_ask")

    async def test_d2_the_asker_and_another_member_get_no_row(self, w):
        p = w.p
        _person_ask(p, p.org_a, w.task, ONE, "Only for one")
        asker = _principal(ASKER, p.org_a)
        async with _session(p) as call:
            got_asker = await call.waiting(asker)
            total_asker = await call.total(asker)
            got_two = await call.waiting(w.two)
            total_two = await call.total(w.two)
        for answer, total in ((got_asker, total_asker), (got_two, total_two)):
            assert not _ids(answer, "person_ask")
            assert not _ids(answer, "decision")
            assert "Only for one" not in json.dumps(answer)
            assert total["count"] == 0

    async def test_d3_no_row_for_a_task_the_addressee_cannot_open(self, w):
        p = w.p
        hidden = _person_ask(p, p.org_a, w.hidden, ONE, "Hidden task")
        # A task that the addressee could open, then lost: the grant goes.
        moved = _seed_task(p, p.org_a, ASKER, grants=(ASKER, ONE))
        lost = _person_ask(p, p.org_a, moved, ONE, "Moved out of reach")
        with p.admin_engine.begin() as c:
            c.execute(text(
                "DELETE FROM pm_project_grants WHERE subject = :s AND project_id = "
                "(SELECT project_id FROM pm_tasks WHERE id = CAST(:t AS uuid))"),
                {"s": ONE, "t": moved})
        async with _session(p) as call:
            answer = await call.waiting(w.one)
            total = await call.total(w.one)
        assert f"person_ask:{hidden}" not in _ids(answer)
        assert f"person_ask:{lost}" not in _ids(answer)
        assert not _ids(answer, "person_ask")
        assert "Hidden task" not in json.dumps(answer)
        assert "Moved out of reach" not in json.dumps(answer)
        assert total["count"] == 0

    async def test_d4_no_person_ask_crosses_two_orgs(self, w):
        p = w.p
        a_ask = _person_ask(p, p.org_a, w.task, ONE, "Org A ask")
        # Org B: the SAME address as member one of org A, and its own member.
        b_same = _person_ask(p, p.org_b, w.task_b, ONE, "Org B same", asker=BEE)
        b_own = _person_ask(p, p.org_b, w.task_b, BEE, "Org B own", asker=ONE)
        async with _session(p) as call:
            in_a = await call.waiting(w.one)
            one_in_b = await call.waiting(w.one_b)
            in_b = await call.waiting(w.bee)
        assert _ids(in_a, "person_ask") == {f"person_ask:{a_ask}"}
        # The same address in an org B session reads no org A row. (That
        # address is no member of org B, so its org B ask is not deliverable.)
        assert f"person_ask:{a_ask}" not in _ids(one_in_b)
        assert f"person_ask:{b_same}" not in _ids(in_a)
        assert _ids(in_b, "person_ask") == {f"person_ask:{b_own}"}
        assert "Org B" not in json.dumps(in_a)
        assert "Org A" not in json.dumps(one_in_b) + json.dumps(in_b)

    async def test_d5_an_answered_withdrawn_or_expired_ask_gives_no_row(self, w):
        p = w.p
        gone = {_person_ask(p, p.org_a, w.task, ONE, f"Ask {state}", state=state)
                for state in ("answered", "withdrawn", "expired")}
        async with _session(p) as call:
            answer = await call.waiting(w.one)
            total = await call.total(w.one)
        assert not _ids(answer, "person_ask")
        assert not ({f"person_ask:{g}" for g in gone} | {f"decision:{g}" for g in gone}) & _ids(answer)
        assert total["count"] == 0
        assert answer["sources"]["person_ask"] == "ok"

    async def test_d6_both_routes_404_with_waiting_off_and_absent_with_decisions_off(
            self, w, monkeypatch):
        from acb_common import get_settings

        p = w.p
        _person_ask(p, p.org_a, w.task, ONE, "Behind a flag")
        async with _session(p) as call:
            monkeypatch.setattr(get_settings(), "decisions_orgs", "")
            answer = await call.waiting(w.one)
            assert answer["sources"]["person_ask"] == "absent"
            assert answer["sources"]["decision"] == "absent"
            assert "Behind a flag" not in json.dumps(answer)
            monkeypatch.setattr(get_settings(), "decisions_orgs", "*")
            monkeypatch.setattr(get_settings(), "waiting_orgs", "")
            for path in ("/shell/waiting", "/shell/waiting/count"):
                got = await call(w.one, path)
                assert got.status_code == 404, path
                assert "Behind a flag" not in got.text

    async def test_exactly_the_limit_is_not_capped(self, w, monkeypatch):
        from gateway.routes.projects import decisions

        p = w.p
        monkeypatch.setattr(decisions, "LIST_LIMIT", 2)
        for n in range(2):
            _person_ask(p, p.org_a, w.task, ONE, f"Ask {n}")
        async with _session(p) as call:
            answer = await call.waiting(w.one)
            total = await call.total(w.one)
        assert len(_ids(answer, "person_ask")) == 2
        assert "person_ask" not in answer["capped"]
        assert "person_ask" not in total["capped"]
        assert total["count"] == 2

    async def test_a_drop_of_hidden_tasks_never_hides_a_cut(self, w, monkeypatch):
        """F1: ``more`` reads the rows before the drop. Two newer asks on a
        hidden task fill the limit, so the older visible ask is cut. The
        answer must say capped, never an empty list that reads complete."""
        from gateway.routes.projects import decisions

        p = w.p
        monkeypatch.setattr(decisions, "LIST_LIMIT", 2)
        _person_ask(p, p.org_a, w.task, ONE, "Older visible ask", older=True)
        for n in range(2):
            _person_ask(p, p.org_a, w.hidden, ONE, f"Hidden ask {n}")
        async with _session(p) as call:
            answer = await call.waiting(w.one)
            total = await call.total(w.one)
        assert "Hidden ask" not in json.dumps(answer)
        assert "person_ask" in answer["capped"]
        assert "person_ask" in total["capped"]

    async def test_the_person_ask_read_is_capped_when_it_stops(self, w, monkeypatch):
        from gateway.routes.projects import decisions

        p = w.p
        monkeypatch.setattr(decisions, "LIST_LIMIT", 2)
        for n in range(3):
            _person_ask(p, p.org_a, w.task, ONE, f"Ask {n}")
        async with _session(p) as call:
            answer = await call.waiting(w.one)
            total = await call.total(w.one)
        assert len(_ids(answer, "person_ask")) == 2
        assert "person_ask" in answer["capped"]
        assert "person_ask" in total["capped"]


# ── AP-1b: the agent question and the archive request ──────────────────────

#: A member of org A who can open no task here. ``for`` can name them.
OUTSIDE = "outside@waiting-r8.test"
#: A member of org A who leaves the org (status ``suspended``).
GONE = "gone@waiting-r8.test"
#: A member of org A with the role admin, who can open the task.
BOSS = "boss@waiting-r8.test"

CLAUDE_CODE = "mcp:claude.ai:claude-code"


def _agent_run(p: Any, org: str, task: str, member: str, *, status: str = "awaiting",
               body: str = SECRET, ask_for: str | None = None, archive: bool = False,
               label: str | None = None, via: str = CLAUDE_CODE, answered: bool = False,
               minutes_ago: int = 0) -> tuple[str, str]:
    """One agent run with one elicitation, written past the service guards on
    purpose: a case needs a ``for`` that names a person who has since left, and
    a run of another org with the same address. Returns ``(run id, question
    id)``. ``answered`` adds a reply, so the question is no longer open."""
    rid, qid = str(uuid.uuid4()), str(uuid.uuid4())
    content: dict[str, Any] = {"body": body}
    if ask_for is not None:
        content["for"] = ask_for
    meta = ({"request": {"kind": "archive_task", "expires_at": "2099-01-01T00:00:00+00:00"}}
            if archive else None)
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_agent_runs (id, organization_id, task_id, member_email, "
            "client_via, status, started_by, agent_label) VALUES (CAST(:i AS uuid), "
            "CAST(:o AS uuid), CAST(:t AS uuid), :m, :v, :s, :m, :l)"),
            {"i": rid, "o": org, "t": task, "m": member, "v": via, "s": status, "l": label})
        c.execute(text(
            "INSERT INTO pm_agent_run_activities (id, organization_id, run_id, task_id, "
            "type, content, content_metadata, actor, actor_via, created_at) VALUES "
            "(CAST(:q AS uuid), CAST(:o AS uuid), CAST(:i AS uuid), CAST(:t AS uuid), "
            "'elicitation', CAST(:c AS jsonb), CAST(:md AS jsonb), :m, :v, "
            "now() - make_interval(mins => :ago))"),
            {"q": qid, "o": org, "i": rid, "t": task, "c": json.dumps(content),
             "md": json.dumps(meta) if meta is not None else None, "m": member, "v": via,
             "ago": minutes_ago})
        if answered:
            c.execute(text(
                "INSERT INTO pm_agent_run_activities (organization_id, run_id, task_id, "
                "type, content, actor, in_reply_to) VALUES (CAST(:o AS uuid), "
                "CAST(:i AS uuid), CAST(:t AS uuid), 'prompt', '{}'::jsonb, :m, "
                "CAST(:q AS uuid))"),
                {"o": org, "i": rid, "t": task, "m": member, "q": qid})
    return rid, qid


def _assign(p: Any, org: str, task: str, who: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_task_assignees (organization_id, task_id, assignee, assigned_by) "
            "VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :a, :a)"),
            {"o": org, "t": task, "a": who})


def _watch(p: Any, org: str, task: str, who: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_task_watchers (organization_id, task_id, watcher, created_by) "
            "VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :a, :a)"),
            {"o": org, "t": task, "a": who})


def _boss(org: str) -> Any:
    """A person with the role admin, from the session."""
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=BOSS, role=UserRole.EMPLOYEE,
                       access=build_access(list(FEATURES), roles=("admin",)),
                       organization_id=org)


def _agent_ids(answer: dict[str, Any]) -> set[str]:
    return _ids(answer, "agent_question") | _ids(answer, "archive_request")


def _agent_count(total: dict[str, Any]) -> int:
    return int(total["count"])


class TestTheAgentQuestion:
    """AP-1b (``waiting_on_me.md`` §8 D1 to D10, §4.5 step 0 and step 1, §7.3).

    Two orgs, and two members of org A (``ONE`` and ``TWO``) who can both open
    the task. ``ONE`` is the run's member in each case unless the case says
    other. Each case seeds no decision, chat card, app request or held write,
    so the count is the agent rows alone.

    **Mutations (R7).** Commit first, apply one, run this class, see red, and
    restore with ``git checkout -- <file>``. ``Q`` is
    ``routes/projects/agent_questions.py``.

    * MD1. ``Q`` ``waiting_on_sql``: read ``lower(t.created_by) = :me`` in
      place of the run's member, the first reason of ``why``. Red:
      ``test_d1_a_question_lists_for_the_run_member_only``.
    * MD1b. ``Q`` ``read_waiting_on``: drop ``if addressee != me: continue``,
      so the member keeps a row that the named person holds. Red:
      ``test_d2_with_the_flag_on_the_named_person_holds_it``.
    * MD2. ``Q`` ``read_waiting_on``: read ``named = False``, so step 0 never
      applies. Red: ``test_d2_with_the_flag_on_the_named_person_holds_it``.
    * MD2F. ``Q`` ``read_waiting_on``: take the named address with no
      ``named_person_stands`` test (no fall back). Red:
      ``test_d2_the_read_falls_back_to_the_member``.
    * MD3. ``Q`` ``read_waiting_on``: drop ``run.answerable`` from the test of
      step 0, so a typed request that names a person waits on that person.
      Red: ``test_d3_an_archive_request_waits_on_the_member_only``.

    The ``member`` test of ``named_person_stands`` is defence in depth.
    ``deliverable`` already drops a person who is not active, because
    ``resolve_organization_id`` reads ``status = 'active'``, and
    ``task_visibility_clause`` then matches no org. So no case can see that
    test go alone.
    """

    async def test_d1_a_question_lists_for_the_run_member_only(self, w):
        p = w.p
        # TWO is an assignee and a watcher, ASKER created the task, and BOSS
        # holds the role admin. Each can open the task.
        task = _seed_task(p, p.org_a, ASKER, grants=(ASKER, ONE, TWO, BOSS))
        _seed_member(p, p.org_a, BOSS)
        _assign(p, p.org_a, task, TWO)
        _watch(p, p.org_a, task, TWO)
        rid, _ = _agent_run(p, p.org_a, task, ONE)
        others = (w.two, _principal(ASKER, p.org_a), _boss(p.org_a))
        async with _session(p) as call:
            one = await call.waiting(w.one)
            one_total = await call.total(w.one)
            seen = [(await call.waiting(u), await call.total(u)) for u in others]
        assert _ids(one, "agent_question") == {f"agent_question:{rid}"}
        assert not _ids(one, "archive_request")
        assert _agent_count(one_total) == 1
        for answer, total in seen:
            assert not _agent_ids(answer)
            assert _agent_count(total) == 0
            assert SECRET not in json.dumps(answer)

    async def test_d1_with_the_flag_off_for_is_ignored(self, w):
        p = w.p
        rid, _ = _agent_run(p, p.org_a, w.task, ONE, ask_for=TWO)
        async with _session(p) as call:
            one = await call.waiting(w.one)
            two = await call.waiting(w.two)
            two_total = await call.total(w.two)
        assert _ids(one, "agent_question") == {f"agent_question:{rid}"}
        assert not _agent_ids(two)
        assert _agent_count(two_total) == 0

    async def test_d2_with_the_flag_on_the_named_person_holds_it(self, w, monkeypatch):
        from acb_common import get_settings

        p = w.p
        monkeypatch.setattr(get_settings(), "agent_questions_orgs", p.org_a)
        rid, _ = _agent_run(p, p.org_a, w.task, ONE, ask_for=TWO.upper())
        async with _session(p) as call:
            one = await call.waiting(w.one)
            one_total = await call.total(w.one)
            two = await call.waiting(w.two)
            two_total = await call.total(w.two)
        assert _ids(two, "agent_question") == {f"agent_question:{rid}"}
        assert _agent_count(two_total) == 1
        # The run's member gets no row for it, and no count.
        assert not _agent_ids(one)
        assert _agent_count(one_total) == 0

    async def test_d2_the_read_falls_back_to_the_member(self, w, monkeypatch):
        """Step 0 counts only for a person who is active and can open the task
        at the time of the read. Else the run's member holds the wait."""
        from acb_common import get_settings

        p = w.p
        monkeypatch.setattr(get_settings(), "agent_questions_orgs", "*")
        for who in (OUTSIDE, GONE):
            _seed_member(p, p.org_a, who)
        # GONE could open the task, then left the org.
        left = _seed_task(p, p.org_a, ASKER, grants=(ASKER, ONE, GONE))
        _assign(p, p.org_a, left, GONE)
        with p.admin_engine.begin() as c:
            c.execute(text("UPDATE app_user SET status = 'suspended' WHERE email = :e"),
                      {"e": GONE})
        # OUTSIDE is active and cannot open the task.
        hidden_from = _seed_task(p, p.org_a, ASKER, grants=(ASKER, ONE))
        r_left, _ = _agent_run(p, p.org_a, left, ONE, ask_for=GONE)
        r_hidden, _ = _agent_run(p, p.org_a, hidden_from, ONE, ask_for=OUTSIDE)
        gone = _principal(GONE, p.org_a)
        outside = _principal(OUTSIDE, p.org_a)
        async with _session(p) as call:
            one = await call.waiting(w.one)
            one_total = await call.total(w.one)
            got_gone = await call.waiting(gone)
            got_outside = await call.waiting(outside)
        assert _ids(one, "agent_question") == {f"agent_question:{r_left}",
                                               f"agent_question:{r_hidden}"}
        assert _agent_count(one_total) == 2
        assert not _agent_ids(got_gone)
        assert not _agent_ids(got_outside)

    async def test_d3_an_archive_request_waits_on_the_member_only(self, w, monkeypatch):
        from acb_common import get_settings

        p = w.p
        monkeypatch.setattr(get_settings(), "agent_questions_orgs", "*")
        # The member created the task and is an assignee. The request names
        # TWO in ``for`` (no route writes that, so it goes past the guards).
        task = _seed_task(p, p.org_a, ONE, grants=(ONE, TWO))
        _assign(p, p.org_a, task, ONE)
        _assign(p, p.org_a, task, TWO)
        rid, _ = _agent_run(p, p.org_a, task, ONE, archive=True, ask_for=TWO)
        async with _session(p) as call:
            one = await call.waiting(w.one)
            one_total = await call.total(w.one)
            two = await call.waiting(w.two)
            two_total = await call.total(w.two)
        assert _ids(one, "archive_request") == {f"archive_request:{rid}"}
        assert not _ids(one, "agent_question")
        assert _agent_count(one_total) == 1
        assert not _agent_ids(two)
        assert _agent_count(two_total) == 0

    async def test_d4_no_row_for_a_task_the_member_cannot_open_or_a_closed_task(self, w):
        p = w.p
        r_hidden, _ = _agent_run(p, p.org_a, w.hidden, ONE)
        closed = _seed_task(p, p.org_a, ASKER, grants=(ASKER, ONE))
        r_closed, _ = _agent_run(p, p.org_a, closed, ONE)
        with p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_tasks SET archived_at = now() WHERE id = CAST(:t AS uuid)"),
                      {"t": closed})
        async with _session(p) as call:
            one = await call.waiting(w.one)
            total = await call.total(w.one)
        assert not {f"agent_question:{r_hidden}", f"agent_question:{r_closed}"} & _ids(one)
        assert not _agent_ids(one)
        assert _agent_count(total) == 0
        assert one["sources"]["agent_question"] == "ok"

    async def test_d5_no_row_crosses_two_orgs(self, w):
        p = w.p
        r_a, _ = _agent_run(p, p.org_a, w.task, ONE)
        # Org B: a run of the SAME address as member one, and one of its own.
        r_same, _ = _agent_run(p, p.org_b, w.task_b, ONE)
        own_b = _seed_task(p, p.org_b, BEE, grants=(BEE,))
        r_own, _ = _agent_run(p, p.org_b, own_b, BEE)
        async with _session(p) as call:
            in_a = await call.waiting(w.one)
            one_in_b = await call.waiting(w.one_b)
            in_b = await call.waiting(w.bee)
        assert _agent_ids(in_a) == {f"agent_question:{r_a}"}
        assert f"agent_question:{r_a}" not in _agent_ids(one_in_b)
        assert _agent_ids(in_b) == {f"agent_question:{r_own}"}
        assert f"agent_question:{r_same}" not in _agent_ids(in_a) | _agent_ids(in_b)

    async def test_d6_a_run_that_left_awaiting_gives_no_row(self, w):
        p = w.p
        for status in ("in_progress", "completed", "stopped"):
            task = _seed_task(p, p.org_a, ASKER, grants=(ASKER, ONE))
            _agent_run(p, p.org_a, task, ONE, status=status)
        answered = _seed_task(p, p.org_a, ASKER, grants=(ASKER, ONE))
        _agent_run(p, p.org_a, answered, ONE, answered=True)
        async with _session(p) as call:
            one = await call.waiting(w.one)
            total = await call.total(w.one)
        assert not _agent_ids(one)
        assert _agent_count(total) == 0

    async def test_d7_absent_when_runs_are_off_or_projects_is_not_held(self, w, monkeypatch):
        from acb_common import get_settings
        from gateway.routes.projects import agent_questions

        p = w.p
        _agent_run(p, p.org_a, w.task, ONE)
        no_projects = _principal(ONE, p.org_a, features=("feature:chat",))
        async with _session(p) as call:
            answer = await call.waiting(no_projects)
            for kind in ("agent_question", "archive_request"):
                assert answer["sources"][kind] == "absent", kind
            monkeypatch.setattr(get_settings(), "agent_runs_enabled", False)
            answer = await call.waiting(w.one)
            for kind in ("agent_question", "archive_request"):
                assert answer["sources"][kind] == "absent", kind
            assert not _agent_ids(answer)
            monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)

            async def _broken(*_a: Any, **_kw: Any) -> list[dict[str, Any]]:
                raise RuntimeError("the agent run read failed")

            monkeypatch.setattr(agent_questions, "read_waiting_on", _broken)
            answer = await call.waiting(w.one)
            total = await call.total(w.one)
        for kind in ("agent_question", "archive_request"):
            assert answer["sources"][kind] == "failed", kind
            assert total["sources"][kind] == "failed", kind
            assert kind not in answer["totals"]
        assert not _agent_ids(answer)

    async def test_d8_the_count_holds_each_run_once_and_names_the_cap(self, w):
        from gateway.routes.shell.needs import PER_APP

        p = w.p
        archive_task = _seed_task(p, p.org_a, ASKER, grants=(ASKER, ONE))
        _agent_run(p, p.org_a, archive_task, ONE, archive=True)
        for n in range(PER_APP + 1):
            task = _seed_task(p, p.org_a, ASKER, grants=(ASKER, ONE))
            _agent_run(p, p.org_a, task, ONE, minutes_ago=n + 1)
        async with _session(p) as call:
            answer = await call.waiting(w.one)
            total = await call.total(w.one)
        assert len(_ids(answer, "agent_question")) == PER_APP
        assert answer["totals"]["agent_question"] == PER_APP + 1
        assert answer["totals"]["archive_request"] == 1
        assert "agent_question" in answer["capped"]
        assert "archive_request" not in answer["capped"]
        assert total["count"] == PER_APP + 2
        assert "agent_question" in total["capped"]

    async def test_d8_below_the_cap_the_count_equals_the_rows(self, w):
        p = w.p
        _agent_run(p, p.org_a, w.task, ONE)
        other = _seed_task(p, p.org_a, ASKER, grants=(ASKER, ONE))
        _agent_run(p, p.org_a, other, ONE, archive=True)
        async with _session(p) as call:
            answer = await call.waiting(w.one)
            total = await call.total(w.one)
        assert total["count"] == len(answer["items"]) == 2
        assert not answer["capped"]

    def test_d9_the_seam_writes_no_sql_and_the_read_owns_the_rule(self):
        import inspect

        from gateway.routes.projects import agent_questions
        from gateway.routes.shell import needs, waiting

        code = inspect.getsource(waiting)
        for word in ("SELECT ", " FROM pm_", "text(", "_tenant_session", "get_db"):
            assert word not in code, word
        registered = set(needs.REGISTRY) | {prov.source for prov in needs.REGISTRY.values()}
        assert not {"agent_question", "archive_request"} & registered
        assert {"agent_question", "archive_request"} <= {prov.source for prov in waiting.PROVIDERS}
        assert {"agent_question", "archive_request"} <= set(waiting.KINDS)
        from gateway.routes.projects.core import Visibility
        from gateway.routes.projects.core import task_visibility_clause as clause

        vis = Visibility(unrestricted=False, email="x@y.test", groups=())
        sql = agent_questions.waiting_on_sql(vis, named=True)
        assert clause(vis, "t") in sql
        assert "why" not in inspect.getsource(agent_questions.read_waiting_on).replace(
            "``why``", "")

    async def test_d10_the_row_names_the_task_the_label_and_the_time(self, w):
        p = w.p
        rid, _ = _agent_run(p, p.org_a, w.task, ONE, label="lane-devx", minutes_ago=30)
        other = _seed_task(p, p.org_a, ASKER, grants=(ASKER, ONE))
        r_client, _ = _agent_run(p, p.org_a, other, ONE, archive=True, minutes_ago=5)
        with p.admin_engine.begin() as c:
            asked = c.execute(text(
                "SELECT created_at FROM pm_agent_run_activities WHERE run_id = CAST(:r AS uuid)"),
                {"r": rid}).scalar_one()
        async with _session(p) as call:
            got = await call(w.one, "/shell/waiting")
        assert got.status_code == 200
        assert SECRET not in got.text
        rows = {r["id"]: r for r in got.json()["items"]}
        row = rows[f"agent_question:{rid}"]
        assert set(row) == {"id", "kind", "title", "waiter", "href", "since", "acts"}
        assert row["kind"] == "agent_question"
        assert row["title"] == "Fix the extruder"
        assert row["waiter"] == "lane-devx"
        assert row["href"] == f"/projects?task={w.task}"
        from datetime import datetime

        assert datetime.fromisoformat(row["since"]) == asked
        assert [(a["id"], a["label"], a["way"], a["href"]) for a in row["acts"]] == [
            ("answer", "Answer", "open", f"/projects?task={w.task}")]
        typed = rows[f"archive_request:{r_client}"]
        assert typed["waiter"] == "Claude Code"
        assert typed["title"] == "Fix the extruder"
        # Oldest first.
        ids = [r["id"] for r in got.json()["items"]]
        assert ids.index(f"agent_question:{rid}") < ids.index(f"archive_request:{r_client}")

    def test_d10_with_no_label_and_no_client_the_waiter_is_an_agent(self):
        from gateway.routes.shell import waiting

        assert waiting._agent_waiter({"agent_label": None, "client_via": None}) == "An agent"
        assert waiting._agent_waiter({"agent_label": "  ", "client_via": CLAUDE_CODE}) == (
            "Claude Code")
