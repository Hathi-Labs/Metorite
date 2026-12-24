"""Task 5144 (R8): the commitment routes show a mail detail to the mailbox owner only.

Follow-up of task 5134 (D-EM-4). ``POST /tasks/capture/from-reply/detect``
and ``/create`` look up an OPEN commitment task by ``origin.thread_id``. The
lookup ran over ALL of the caller's My Tasks, and that set holds the tasks that
are only ASSIGNED to the caller. ``_account_owner`` checks only the account id
of the request. So RITA, who owns any mailbox, sent her own account id and the
thread id of OWEN. ``already_captured.origin`` then gave her the mailbox id,
the mail id, the subject and the sender of OWEN's mail.

The rule (``routes/tasks/capture_email.py``):

* The lookup matches a task only when ``origin.account_id`` is the mailbox
  that the caller proved she owns (``items_by_origin(account_id=...)``).
* Each task that the two routes return goes through ``public_origin`` and
  ``reveal_owned_origins``, so a non-owner reads ``{"kind": "email"}`` only.

Each test runs the REAL routes as a NON-privileged role on a promoted catalog
of its own, so FORCE RLS binds every read. One organization holds:

* OWEN, who owns the mailbox BOX. ``email_accounts.user_id`` and his session
  address keep a mixed case.
* RITA, who owns the mailbox RITA_BOX. She is assigned to OWEN's commitment
  tasks.
* THREAD is in BOX only. SHARED is in BOX and in RITA_BOX, as one Outlook
  ``conversationId`` can be.

The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass::

    uv run pytest tests/unit/test_capture_from_reply_origin_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import access as access_module
from acb_auth import require_authenticated
from acb_auth.access import invalidate as invalidate_access
from fastapi import FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.r8_roles import alter_role
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database
from tests.unit.test_projects_mine_r8 import (
    _DB_GATE,
    _URL,
    INTERNAL,
    _board,
    _drop_database,
    _Seeder,
)

pytestmark = _DB_GATE

_APP_ROLE = "acb_app_t5144"
_APP_PW = "t5144_scratch_pw"
DOMAIN = "origin5144.test"
#: OWEN's session address keeps a mixed case, and so does his mailbox row.
OWEN = "Owen@Origin5144.Test"
RITA = f"rita@{DOMAIN}"

#: Each mail value is distinct, so a search of the body text names the leak.
SUBJECT = "Subject-5144-secret-quote"
FROM_NAME = "Sender-5144 Hidden"
FROM_EMAIL = "sender5144@vendor.example"
THREAD = "thread-5144-owen-only"
SHARED = "conv-5144-both-boxes"
BODY = "body-5144-commitment-text"
NOW = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


def _origin(box: str, email_id: str, thread: str) -> dict:
    return {"kind": "email", "account_id": box, "email_id": email_id,
            "thread_id": thread, "subject": SUBJECT, "from_name": FROM_NAME,
            "from_email": FROM_EMAIL, "body": BODY, "commitment": True}


def _box(s: _Seeder, user_id: str) -> str:
    return str(s.one(
        "INSERT INTO email_accounts (user_id, provider, email_address,"
        " credentials_encrypted, initial_sync_done, organization_id)"
        " VALUES (:u, 'microsoft', :a, 'x', true, CAST(:o AS uuid)) RETURNING id",
        u=user_id, a=f"box-{uuid.uuid4().hex[:6]}@{DOMAIN}", o=s.org))


def _sent(s: _Seeder, box: str, thread: str) -> str:
    """One sent mail of *thread* in *box*."""
    return str(s.one(
        "INSERT INTO email_messages (id, account_id, provider_message_id,"
        " thread_id, folder, from_address, to_addresses, cc_addresses, subject,"
        " body_text, snippet, received_at, organization_id) VALUES"
        " (CAST(:id AS uuid), CAST(:a AS uuid), :pid, :th, 'sent',"
        " CAST(:fr AS jsonb), '[]'::jsonb,"
        " '[]'::jsonb, 'Re: own subject', 'b', 'b', :at, CAST(:o AS uuid))"
        " RETURNING id",
        id=str(uuid.uuid4()), a=box, pid=f"p5144-{uuid.uuid4().hex[:8]}",
        th=thread,
        fr=json.dumps({"name": "Me", "email": "me@x.test"}), at=NOW, o=s.org))


@pytest.fixture(scope="module")
def world():
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_t5144"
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
                           "VALUES (:id, 't5144', 't5144')"), {"id": org})
        s = _Seeder(eng, org, "t5144")
        for who in (OWEN.lower(), RITA):
            s.member(who, ["feature:projects", "feature:tasks"])

        box = _box(s, OWEN)
        rita_box = _box(s, RITA)
        _sent(s, box, THREAD)
        _sent(s, box, SHARED)
        _sent(s, rita_box, SHARED)

        team = _board(s, "Team", by=OWEN.lower(), grant_to="org")
        t: dict[str, str] = {}
        mail_ids: dict[str, str] = {}

        def shared(key: str, thread: str) -> None:
            """A commitment task of OWEN's mailbox, assigned to RITA too."""
            tid = s.task(key, team.id, team.todo, by=OWEN.lower(), assignee=OWEN.lower())
            s.assign(tid, RITA, by=OWEN.lower())
            mail_ids[key] = str(uuid.uuid4())
            s.one("UPDATE pm_tasks SET origin = CAST(:o AS jsonb)"
                  " WHERE id = CAST(:t AS uuid) RETURNING id",
                  o=json.dumps(_origin(box, mail_ids[key], thread)), t=tid)
            t[key] = tid

        shared("owens", THREAD)
        shared("owens_shared", SHARED)

        w = SimpleNamespace(
            admin=eng, org=org, t=t, box=box, rita_box=rita_box, mail_ids=mail_ids,
            app_dsn=ded.set(username=_APP_ROLE, password=_APP_PW)
            .render_as_string(hide_password=False))
        yield w
    finally:
        # A failed seed drops the database too.
        eng.dispose()
        _drop_database(admin_url, dedicated)


@pytest.fixture
def armed(monkeypatch, world):
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.setattr(access_module, "_tables_missing", False)

    from gateway.routes.projects import personal
    from gateway.routes.tasks import capture_email as ce
    from gateway.routes.tasks import projects_decide

    async def no_emit(*_a: Any, **_k: Any) -> None:
        return None

    async def no_commitment(**_kw: Any) -> dict[str, Any]:
        # The gate says no, so the body of a detect holds no draft.
        return {"is_commitment": False}

    monkeypatch.setattr(personal, "emit", no_emit)
    monkeypatch.setattr(projects_decide, "commitment", no_commitment)
    monkeypatch.setattr(ce, "_tag_thread_task_category", no_emit)
    invalidate_access()
    try:
        yield world
    finally:
        invalidate_access()


def _gateway() -> FastAPI:
    from gateway.routes.tasks import router as tasks_router

    app = FastAPI(dependencies=[require_authenticated(public=frozenset())])
    app.include_router(tasks_router)
    return app


async def _post(w, email: str, path: str, body: dict) -> httpx.Response:
    headers = {"Authorization": f"Bearer {INTERNAL}", "X-User-Email": email}

    async def _go() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=_gateway()), base_url="http://gw",
        ) as client:
            return await client.post(path, headers=headers, json=body)

    async with tenant_engine_scope(w.app_dsn):
        return await asyncio.create_task(_go())


async def _detect(w, email: str, box: str, thread: str) -> httpx.Response:
    return await _post(w, email, "/tasks/capture/from-reply/detect", {
        "account_id": box, "thread_id": thread, "body": "I will send it."})


async def _create(w, email: str, box: str, thread: str) -> httpx.Response:
    return await _post(w, email, "/tasks/capture/from-reply/create", {
        "account_id": box, "thread_id": thread,
        "draft": {"title": "Send the quote", "disposition": "NEXT"}})


def _no_owen_mail(w, text_: str, where: str, *, thread: str | None) -> None:
    """No value of OWEN's mail is anywhere in the serialized body. *thread* is
    the thread id to look for too, or None when the caller sent it herself."""
    values = [SUBJECT, FROM_NAME, FROM_EMAIL, BODY, w.box, *w.mail_ids.values(),
              *w.t.values()]
    if thread is not None:
        values.append(thread)
    for value in values:
        assert value not in text_, f"{where}: {value!r} leaked"


def _full(origin: dict, w, key: str, thread: str) -> None:
    assert origin["subject"] == SUBJECT, origin
    assert origin["from_name"] == FROM_NAME and origin["from_email"] == FROM_EMAIL
    assert origin["account_id"] == w.box and origin["thread_id"] == thread
    assert origin["email_id"] == w.mail_ids[key] and origin["body"] == BODY


class TestANonOwnerReadsNoMailOfAnotherMailbox:
    async def test_detect_and_create_with_her_box_and_owens_thread(self, armed):
        """RITA owns RITA_BOX. THREAD is in OWEN's mailbox only, and a task
        that is assigned to her carries it. Detect runs first, so no task of
        hers has THREAD yet."""
        w = armed
        r = await _detect(w, RITA, w.rita_box, THREAD)
        assert r.status_code == 200, r.text
        assert r.json()["already_captured"] is None, r.text
        _no_owen_mail(w, r.text, "detect", thread=THREAD)

        r = await _create(w, RITA, w.rita_box, THREAD)
        assert r.status_code == 200, r.text
        item = r.json()["item"]
        assert r.json()["created"] is True, r.text
        assert item["id"] not in w.t.values(), r.text
        # Her new task hangs on HER mailbox. She sent THREAD, so it may appear.
        assert item["origin"]["account_id"] == w.rita_box, item["origin"]
        _no_owen_mail(w, r.text, "create", thread=None)

    @pytest.mark.parametrize("route", ["detect", "create"])
    async def test_a_box_she_does_not_own_stays_a_404(self, armed, route):
        w = armed
        call = _detect if route == "detect" else _create
        r = await call(w, RITA, w.box, THREAD)
        assert r.status_code == 404, r.text
        _no_owen_mail(w, r.text, route, thread=THREAD)


class TestTheSameThreadIdInTwoMailboxesDoesNotCross:
    async def test_her_own_thread_makes_her_own_task_once(self, armed):
        """SHARED is in both mailboxes. RITA's detect finds no task of OWEN.
        Her create makes a NEW task on her mailbox, and a second create (the
        account id in upper case) returns that task and makes no second one."""
        w = armed
        r = await _detect(w, RITA, w.rita_box, SHARED)
        assert r.status_code == 200, r.text
        assert r.json()["already_captured"] is None, r.text
        _no_owen_mail(w, r.text, "detect shared", thread=SHARED)

        r = await _create(w, RITA, w.rita_box, SHARED)
        assert r.status_code == 200, r.text
        first = r.json()
        assert first["created"] is True, r.text
        assert first["item"]["id"] not in w.t.values()
        assert first["item"]["origin"]["account_id"] == w.rita_box
        assert first["item"]["origin"]["thread_id"] == SHARED
        _no_owen_mail(w, r.text, "create shared", thread=None)

        r = await _create(w, RITA, w.rita_box.upper(), SHARED)
        assert r.status_code == 200, r.text
        again = r.json()
        assert again["created"] is False, r.text
        assert again["item"]["id"] == first["item"]["id"]
        _no_owen_mail(w, r.text, "create shared again", thread=None)

        # Her own task: she owns the mailbox, so she reads its full origin.
        r = await _detect(w, RITA, w.rita_box, SHARED)
        assert r.status_code == 200, r.text
        mine = r.json()["already_captured"]
        assert mine["id"] == first["item"]["id"]
        assert mine["origin"]["account_id"] == w.rita_box
        assert mine["origin"]["thread_id"] == SHARED

        with w.admin.connect() as c:
            count = c.execute(text(
                "SELECT count(*) FROM pm_tasks"
                " WHERE organization_id = CAST(:o AS uuid)"
                " AND origin->>'thread_id' = :th"
                " AND origin->>'commitment' = 'true'"
                " AND lower(origin->>'account_id') = lower(:a)"),
                {"o": w.org, "th": SHARED, "a": w.rita_box}).scalar_one()
        assert count == 1


class TestTheOwnerKeepsTheMailDetail:
    """OWEN's session address and his mailbox row keep a mixed case."""

    async def test_detect_of_his_own_thread(self, armed):
        w = armed
        r = await _detect(w, OWEN, w.box, THREAD)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["is_commitment"] is False
        assert body["already_captured"]["id"] == w.t["owens"]
        _full(body["already_captured"]["origin"], w, "owens", THREAD)

    async def test_create_of_his_own_thread_makes_nothing_new(self, armed):
        w = armed
        r = await _create(w, OWEN, w.box, SHARED)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["created"] is False, r.text
        assert body["item"]["id"] == w.t["owens_shared"]
        _full(body["item"]["origin"], w, "owens_shared", SHARED)
