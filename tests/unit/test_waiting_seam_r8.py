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

* AP-10b, the chat view ``home_read("waiting")`` (``TestTheChatView``): the tool
  sends the real route as the member of the run. Two members and two
  organizations each read only their own rows.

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
                        ("agent_access_enabled", True), ("agent_runs_enabled", True)):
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
        assert one["sources"] == {"decision": "ok", "person_ask": "ok", "chat_ask": "ok",
                                  "app_request": "ok", "held_write": "absent"}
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
        # WAIT-2: the product name, never the slug of the agent that ran.
        assert row["waiter"] == "Metorite" and "mira" not in answer.text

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
                            ("chat_durable_asks", False)):
            monkeypatch.setattr(settings, name, value)
        async with _session(w.p) as call:
            answer = await call.waiting(w.one)
        assert answer["sources"] == {"decision": "absent", "person_ask": "absent",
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


def _chat_app(users: dict[str, Any]) -> Any:
    """The real ``/shell`` router, as the gateway serves the chat: the caller is the
    member that ``X-User-Email`` names, and the server finds the tenant."""
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant
    from fastapi import FastAPI
    from gateway.routes.shell import router

    async def _caller(request: Request) -> Any:
        user = users[request.headers["x-user-email"]]
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = _caller
    return app


class TestTheChatView:
    """AP-10b (task 2227): ``home_read("waiting")`` on the real route."""

    async def _read(self, email: str) -> dict[str, Any]:
        from acb_skills import home_tools as ht

        from tests.unit.test_home_tools import _run

        with _run(user=email):
            return await asyncio.wait_for(ht.home_read("waiting"), _WAIT)

    @staticmethod
    def _rows(got: dict[str, Any]) -> list[dict[str, Any]]:
        return [json.loads(ln) for ln in got["block"].splitlines() if ln.startswith("{")]

    async def test_each_member_and_each_org_reads_only_their_own_rows(self, w, monkeypatch):
        """Item 6, with items 1 and 5. Mutation: send the address of another member
        -> red."""
        from acb_common import get_settings
        from acb_skills import home_tools as ht

        p = w.p
        users = {ONE: w.one, TWO: w.two, BEE: w.bee}
        app = _chat_app(users)
        monkeypatch.setattr(get_settings(), "waiting_chat_orgs", "*", raising=False)
        monkeypatch.setattr(ht, "_transport", lambda: httpx.ASGITransport(app=app))
        d_one = _decision(p, p.org_a, w.task, ONE, "Newer, for one")
        a_one = _person_ask(p, p.org_a, w.task, ONE, "Older, for one", older=True)
        a_two = _person_ask(p, p.org_a, w.task, TWO, "Only for two")
        # Org B holds a row for its own member, and one that names the address of member one.
        a_bee = _person_ask(p, p.org_b, w.task_b, BEE, "Only for org B", asker=ONE)
        _person_ask(p, p.org_b, w.task_b, ONE, "Org B, same address", asker=BEE)
        async with _session(p):
            one, two, bee = [await self._read(who) for who in (ONE, TWO, BEE)]
        # The oldest wait is first, and each row names its decision id.
        assert [(r["id"], r["decision_id"]) for r in self._rows(one)] == [
            (f"person_ask:{a_one}", a_one), (f"decision:{d_one}", d_one)]
        assert [r["id"] for r in self._rows(two)] == [f"person_ask:{a_two}"]
        assert [r["id"] for r in self._rows(bee)] == [f"person_ask:{a_bee}"]
        assert [r["title"] for r in self._rows(two)] == ["Only for two"]
        assert "Org B" not in json.dumps(one) and "for one" not in json.dumps([two, bee])
        assert one["failed_sources"] == two["failed_sources"] == bee["failed_sources"] == []

    async def test_a_source_that_fails_reads_failed_in_the_chat(self, w, monkeypatch):
        """Item 2, through the real providers."""
        from acb_common import get_settings
        from acb_skills import home_tools as ht
        from gateway.routes import chat

        async def _broken(_org: str, _me: str) -> None:
            return None  # the read's own answer for a database error

        app = _chat_app({ONE: w.one})
        monkeypatch.setattr(chat, "_my_waiting_asks", _broken)
        monkeypatch.setattr(get_settings(), "waiting_chat_orgs", "*", raising=False)
        monkeypatch.setattr(ht, "_transport", lambda: httpx.ASGITransport(app=app))
        async with _session(w.p):
            got = await self._read(ONE)
        assert got["count"] == 0 and got["failed_sources"] == ["chat_ask"]
        assert ht.WAITS_NONE not in got["state"] and "did not load" in got["state"]
