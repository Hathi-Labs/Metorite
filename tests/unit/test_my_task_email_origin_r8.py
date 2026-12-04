"""Task 5134 (R8): the my-tasks projection shows a mail detail to the mailbox owner only.

D-EM-4: a mail detail must not leak to a reader of a shared task who does not
own the mailbox. ``pm_tasks.origin`` of a task that an email capture made holds
the subject, the sender, the mailbox id and the thread id. ``_project_task`` in
``routes/projects/personal.py`` serves that column to the inbox, the calendar,
the single read and the led projects.

The rule (``routes/tasks/email_origin.py``):

* The projection writes ``{"kind": "email"}`` and nothing else for an email
  origin. It fails closed.
* ``reveal_owned_origins`` gives the full origin back to the viewer whose
  email equals ``email_accounts.user_id`` of ``origin.account_id``. Case does
  not count.
* A non-email origin passes through.

Each test runs the REAL routes as a NON-privileged role on a promoted catalog
of its own, so FORCE RLS binds every read. One organization holds:

* OWEN, who owns the mailbox BOX. ``email_accounts.user_id`` keeps a mixed
  case, as a session address can.
* RITA, who is assigned to the same tasks and owns no mailbox. She leads the
  team board.
* CARL, who owns the mailbox CARL_BOX and is not assigned to anything.

The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass::

    uv run pytest tests/unit/test_my_task_email_origin_r8.py -v -rs
"""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import access as access_module
from acb_auth.access import invalidate as invalidate_access
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit.r8_roles import alter_role
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database
from tests.unit.test_projects_mine_r8 import (
    _DB_GATE,
    _URL,
    INTERNAL,
    _board,
    _drop_database,
    _get,
    _Seeder,
)

pytestmark = _DB_GATE

_APP_ROLE = "acb_app_t5134"
_APP_PW = "t5134_scratch_pw"
DOMAIN = "origin5134.test"
OWEN = f"owen@{DOMAIN}"
RITA = f"rita@{DOMAIN}"
CARL = f"carl@{DOMAIN}"

#: Each mail value is distinct, so a search of the body text names the leak.
SUBJECT = "Subject-5134-secret-quote"
FROM_NAME = "Sender-5134 Hidden"
FROM_EMAIL = "sender5134@vendor.example"
THREAD = "thread-5134-abc"
BODY = "body-5134-reply-text"

#: The mail keys that a capture writes. The stripped form holds none of them.
MAIL_KEYS = ("account_id", "email_id", "thread_id", "subject", "from_name",
             "from_email", "body", "commitment")


def _origin(box: str, email_id: str) -> dict:
    return {"kind": "email", "account_id": box, "email_id": email_id,
            "thread_id": THREAD, "subject": SUBJECT, "from_name": FROM_NAME,
            "from_email": FROM_EMAIL, "body": BODY, "commitment": True}


def _set_origin(s: _Seeder, task: str, origin: dict) -> None:
    s.one("UPDATE pm_tasks SET origin = CAST(:o AS jsonb)"
          " WHERE id = CAST(:t AS uuid) RETURNING id",
          o=json.dumps(origin), t=task)


def _box(s: _Seeder, user_id: str) -> str:
    return str(s.one(
        "INSERT INTO email_accounts (user_id, provider, email_address,"
        " credentials_encrypted, initial_sync_done, organization_id)"
        " VALUES (:u, 'microsoft', :a, 'x', true, CAST(:o AS uuid)) RETURNING id",
        u=user_id, a=f"box-{uuid.uuid4().hex[:6]}@{DOMAIN}", o=s.org))


def _block(s: _Seeder, task: str, member: str, at: datetime) -> None:
    """A calendar block of *member* on *task*, so ``/my/calendar`` shows it."""
    s.one(
        "INSERT INTO pm_task_personal (task_id, member_email, scheduled_start,"
        " scheduled_end, organization_id) VALUES (CAST(:t AS uuid), :m, :st,"
        " :en, CAST(:o AS uuid)) RETURNING task_id",
        t=task, m=member, st=at, en=at + timedelta(minutes=30), o=s.org)


@pytest.fixture(scope="module")
def world():
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_t5134"
    _clone_promoted_database(admin_url, dedicated)
    ded = admin_url.set(database=dedicated)
    eng = create_engine(ded, future=True)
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

    org = str(uuid.uuid4())
    with eng.begin() as c:
        c.execute(text("INSERT INTO organization (id, slug, display_name) "
                       "VALUES (:id, 't5134', 't5134')"), {"id": org})
    s = _Seeder(eng, org, "t5134")
    for who in (OWEN, RITA, CARL):
        s.member(who, ["feature:projects", "feature:tasks"])

    # The session address that connected the mailbox keeps its case.
    box = _box(s, "Owen@Origin5134.Test")
    carl_box = _box(s, CARL)

    team = _board(s, "Team", by=OWEN, grant_to="org")
    s.one("UPDATE pm_projects SET lead = :l WHERE id = CAST(:p AS uuid)"
          " RETURNING id", l=RITA, p=team.id)
    owens = _board(s, "Owen led", by=OWEN, grant_to="org")
    s.one("UPDATE pm_projects SET lead = :l WHERE id = CAST(:p AS uuid)"
          " RETURNING id", l=OWEN, p=owens.id)

    at = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=2)
    t: dict[str, str] = {}

    def shared(key: str, origin: dict | None, project=team) -> str:
        tid = s.task(key, project.id, project.todo, by=OWEN, assignee=OWEN)
        s.assign(tid, RITA, by=OWEN)
        if origin is not None:
            _set_origin(s, tid, origin)
        for who in (OWEN, RITA):
            _block(s, tid, who, at)
        t[key] = tid
        return tid

    # Captured from OWEN's mailbox, shared with RITA.
    shared("mail", _origin(box, str(uuid.uuid4())))
    # The same, on the board that OWEN leads, for the led read of the owner.
    shared("mail_led", _origin(box, str(uuid.uuid4())), project=owens)
    # The mailbox of ANOTHER member: neither OWEN nor RITA owns it.
    shared("carls", _origin(carl_box, str(uuid.uuid4())))
    # A mailbox that does not exist.
    shared("ghost", _origin(str(uuid.uuid4()), str(uuid.uuid4())))
    # An account id that is not a uuid.
    shared("odd", _origin("not-a-uuid'; --", str(uuid.uuid4())))
    # An email origin with no account id at all.
    no_box = _origin(box, str(uuid.uuid4()))
    no_box.pop("account_id")
    shared("no_box", no_box)
    # A WhatsApp origin is not mail: it passes through.
    shared("wa", {"kind": "whatsapp", "chat_id": "c-1", "wa_chat_id": "w-1",
                  "wa_message_id": "m-1", "sender_name": "WA sender"})
    # A task typed by hand.
    shared("plain", None)

    w = SimpleNamespace(
        admin=eng, org=org, t=t, box=box, carl_box=carl_box, at=at,
        app_dsn=ded.set(username=_APP_ROLE, password=_APP_PW)
        .render_as_string(hide_password=False))
    yield w
    eng.dispose()
    _drop_database(admin_url, dedicated)


@pytest.fixture
def armed(monkeypatch, world):
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.setattr(access_module, "_tables_missing", False)
    invalidate_access()
    try:
        yield world
    finally:
        invalidate_access()


def _window(w) -> dict[str, str]:
    return {"start": (w.at - timedelta(hours=1)).isoformat(),
            "end": (w.at + timedelta(hours=1)).isoformat()}


async def _rows(w, email: str, route: str) -> tuple[dict[str, dict], str]:
    """``{task id: row}`` of one read route, and the raw body text."""
    if route == "inbox":
        r = await _get(w, email, "/projects/my/inbox",
                       {"include_deferred": "true", "page_size": 100})
    elif route == "calendar":
        r = await _get(w, email, "/projects/my/calendar", _window(w))
    elif route == "led":
        r = await _get(w, email, "/projects/my/led")
    else:
        raise AssertionError(route)
    assert r.status_code == 200, (email, route, r.status_code, r.text)
    body = r.json()
    if route == "led":
        rows = [task for p in body["rows"] for task in p["my_tasks"]]
    else:
        rows = body["rows"]
    return {row["id"]: row for row in rows}, r.text


async def _single(w, email: str, key: str) -> tuple[dict, str]:
    r = await _get(w, email, f"/projects/my/tasks/{w.t[key]}")
    assert r.status_code == 200, (email, key, r.status_code, r.text)
    return r.json(), r.text


def _no_mail(w, text_: str, where: str) -> None:
    """No mail value is anywhere in the serialized body. This catches a key
    that a whitelist forgot, and a value that rides under another name."""
    for value in (SUBJECT, FROM_NAME, FROM_EMAIL, THREAD, BODY, w.box, w.carl_box):
        assert value not in text_, f"{where}: {value!r} leaked"


def _stripped(row: dict, where: str) -> None:
    assert row["origin"] == {"kind": "email"}, (where, row["origin"])


def _full(row: dict, w, where: str) -> None:
    origin = row["origin"]
    assert origin["subject"] == SUBJECT, (where, origin)
    assert origin["from_name"] == FROM_NAME and origin["from_email"] == FROM_EMAIL
    assert origin["account_id"] == w.box and origin["thread_id"] == THREAD
    assert origin["email_id"] and origin["body"] == BODY


#: The keys that no mailbox owner reads, for anybody.
NOBODY_OWNS = ("carls", "ghost", "odd", "no_box")


class TestTheNonOwnerReadsNoMailDetail:
    @pytest.mark.parametrize("route", ["inbox", "calendar"])
    async def test_the_list_reads(self, armed, route):
        rows, body = await _rows(armed, RITA, route)
        for key in ("mail", "mail_led", *NOBODY_OWNS):
            assert armed.t[key] in rows, (route, key)
            _stripped(rows[armed.t[key]], f"{route}:{key}")
        _no_mail(armed, body, route)

    async def test_the_led_read(self, armed):
        rows, body = await _rows(armed, RITA, "led")
        assert armed.t["mail"] in rows
        for key in ("mail", *NOBODY_OWNS):
            _stripped(rows[armed.t[key]], f"led:{key}")
        _no_mail(armed, body, "led")

    @pytest.mark.parametrize("key", ["mail", *NOBODY_OWNS])
    async def test_the_single_read(self, armed, key):
        row, body = await _single(armed, RITA, key)
        _stripped(row, f"single:{key}")
        _no_mail(armed, body, f"single:{key}")


class TestTheOwnerKeepsTheMailDetail:
    @pytest.mark.parametrize("route", ["inbox", "calendar"])
    async def test_the_list_reads(self, armed, route):
        rows, _ = await _rows(armed, OWEN, route)
        _full(rows[armed.t["mail"]], armed, route)
        _full(rows[armed.t["mail_led"]], armed, route)

    async def test_the_led_read(self, armed):
        rows, _ = await _rows(armed, OWEN, "led")
        _full(rows[armed.t["mail_led"]], armed, "led")

    async def test_the_single_read(self, armed):
        row, _ = await _single(armed, OWEN, "mail")
        _full(row, armed, "single")

    async def test_a_mixed_case_viewer_address_still_owns_the_mailbox(self, armed):
        """The header reaches the route in a case that is not the case of
        ``email_accounts.user_id``. The owner still reads the detail."""
        r = await _get(armed, "Owen@origin5134.test",
                       f"/projects/my/tasks/{armed.t['mail']}")
        assert r.status_code == 200, r.text
        _full(r.json(), armed, "mixed case")


class TestNoOwnerMeansNoDetail:
    """A mailbox of another member, a mailbox that does not exist, an account
    id that is not a uuid, and no account id: the owner of BOX reads the
    stripped form too, and the read does not fail."""

    @pytest.mark.parametrize("key", NOBODY_OWNS)
    async def test_the_owner_of_another_box_reads_the_stripped_form(self, armed, key):
        row, body = await _single(armed, OWEN, key)
        _stripped(row, key)
        _no_mail(armed, body, key)


class TestOtherOriginsPassThrough:
    async def test_a_whatsapp_origin_and_a_typed_task_do_not_change(self, armed):
        for who in (OWEN, RITA):
            rows, _ = await _rows(armed, who, "inbox")
            assert rows[armed.t["wa"]]["origin"] == {
                "kind": "whatsapp", "chat_id": "c-1", "wa_chat_id": "w-1",
                "wa_message_id": "m-1", "sender_name": "WA sender"}
            assert rows[armed.t["plain"]]["origin"] is None
