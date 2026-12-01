"""WS-WB WB-5b part 1 — the consumer of the WhatsApp hand-over, on a real database (R8).

Spec: ``project-docs/specs/whatsapp_bots.md`` §14.3 (WB-5b). Task 2656.

This suite runs the REAL consumer (``org_handover.consume_org`` and
``consume_once``), the REAL send function and, for the replay, the REAL
webhook route. It runs against the phase-4 catalog of
``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS role
``acb_app_h3rls``. It skips nothing when a database is set. Meta is a fake at
the one network point of a send (``WhatsAppCloudProvider._post_message``). No
test here reaches Meta or another outside service.

R7 fences named here:

* ``wa-handover-rules``: each rule of the table of §14.3 gives its ledger end,
  its task, its comment and its reply.
* ``wa-handover-once``: the reply goes out once for each hand-over. Twenty
  messages at once, two sweeps at once and a webhook replay add no second
  task, comment or reply. A cancel during the send never sends again, and
  the stale rule ends the row ``reply_unsure``.
* ``wa-handover-tenant``: the sweep of org B never claims a row of org A, and
  org B cannot read or move a thread of org A.
* ``wa-handover-dark``: with the flag off, the consumer reads, claims, makes
  and sends nothing.
* ``wa-handover-comment``: a comment goes through ``record_activity``, never
  ``add_comment``, and notifies nobody. Nothing goes on the bus.
* ``wa-handover-late``, ``wa-handover-lost``, ``wa-handover-merged``: the late
  rule at the whole second, the lost task and the merged task.
* ``wa-handover-poison``: a row whose transaction raises ends ``failed`` with
  ``consumer_error`` on the third try, and it blocks no newer row.
* ``wa-handover-pool``: the hand-over completes on a pool of one connection.
  A send on another account still reads and records while the consumer waits
  on the outbound lock of one account.
* ``wa-handover-logs``: no log line holds a text, a phone, a ``wamid`` or a
  token.
* The repair of part 1, each on two real connections with a forced overlap
  and no sleep: two ledger rows of one new chat (the chat lock), two chats
  under a daily cap of 1 (the capture lock), a stale row list after the task
  closed, a late finish after the stale end, and a fault in the final
  session. A direct call on a dark org writes nothing, an outbound message
  opens nothing, and no error path logs the text of its error.

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=5 && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_wa_handover_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

import httpx
import structlog
from acb_common import get_settings
from fastapi import FastAPI
from sqlalchemy import text

from tests.unit import _github_r8 as g
from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted`` and ``app_engine`` are fixtures used by name, so the import is
# load-bearing even though ruff reads it as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
_SECRET = "wb-5b-r8-app-secret"
_TOKEN = "EAAG-wb5b-r8-token"
_TEXT = "Hello, my order 77 has not come. Call me, Meena."
_MEMBER = "owner@wb5b-r8.test"
_FN = "public.wa_account_for_phone_number_id(text)"
_KEY = "whatsapp_handover"


def _migration() -> Path:
    """The WB-5b migration, found by CONTENT and never by number (R1)."""
    hits = [p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
            if "idx_pm_intake_whatsapp_cap" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, f"expected one WB-5b migration, found {hits}"
    return hits[0]


# ── The world ───────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def granted(promoted):  # noqa: F811
    with promoted.admin_engine.begin() as c:
        c.execute(text(f"GRANT EXECUTE ON FUNCTION {_FN} TO {_APP_ROLE}"))
    return promoted


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_APP_SECRET", _SECRET)
    monkeypatch.setattr(get_settings(), "acb_env", "prod", raising=False)
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", "", raising=False)


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", value, raising=False)


class _Store:
    def encrypt(self, raw: str) -> str:
        return raw

    def decrypt(self, raw: str) -> str:
        return raw


@pytest.fixture()
def meta(monkeypatch: pytest.MonkeyPatch) -> dict:
    """A fake Meta at the one network point of a send, and a record of each
    bus event and each call of ``add_comment``."""
    from acb_llm import key_store
    from gateway.routes.projects import activities
    from ingestion import event_hooks
    from whatsapp_ingestion.providers.cloud_api import WhatsAppCloudProvider

    state: dict = {"payloads": [], "before": None, "events": [], "add_comment": 0}

    async def _post(self, payload):
        state["payloads"].append(payload)
        if state["before"] is not None:
            await state["before"](payload)
        return f"wamid.out{uuid.uuid4().hex}"

    async def _emit(source, event_type, payload, *a, **k):
        state["events"].append((source, event_type))

    async def _add_comment(*a, **k):
        state["add_comment"] += 1
        raise AssertionError("the consumer called add_comment")

    monkeypatch.setattr(WhatsAppCloudProvider, "_post_message", _post)
    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    monkeypatch.setattr(event_hooks, "emit_event", _emit)
    monkeypatch.setattr(activities, "add_comment", _add_comment)
    return state


def _digits(n: int = 15) -> str:
    return str(uuid.uuid4().int)[:n]


def _exec(p: Any, sql: str, **params: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(sql), params)


def _one(p: Any, sql: str, **params: Any) -> Any:
    with p.admin_engine.connect() as c:
        return c.execute(text(sql), params).first()


def _all(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.connect() as c:
        return list(c.execute(text(sql), params).all())


class W:
    """One org number with its project and setting, in one org."""

    def __init__(self, p: Any, org: str) -> None:
        self.p, self.org = p, org
        # A team root is a space, and a space holds no tasks. So the intake
        # project is a project under the root, and it uses the lanes of the root.
        self.root, self.lanes = g.seed_project(p, org, _MEMBER)
        self.project = str(uuid.uuid4())
        _exec(p, "INSERT INTO pm_projects (id, organization_id, name, created_by, "
              "parent_project_id, owns_statuses) VALUES (CAST(:id AS uuid), CAST(:o AS uuid), "
              "'WhatsApp queue', :e, CAST(:r AS uuid), false)",
              id=self.project, o=org, e=_MEMBER, r=self.root)
        self.account, self.pnid = _number(p, org)

    def setting(self, project: str | None = None, reply: str | None = None) -> None:
        value: dict = {"project_id": project or self.project}
        if reply is not None:
            value["reply_text"] = reply
        _exec(self.p, "INSERT INTO org_settings (organization_id, key, value, updated_by, "
              "updated_at) VALUES (CAST(:o AS uuid), :k, CAST(:v AS jsonb), 'seed', now()) "
              "ON CONFLICT (organization_id, key) DO UPDATE SET value = EXCLUDED.value",
              o=self.org, k=_KEY, v=json.dumps(value))

    def chat(self, *, wa_chat_id: str | None = None, kind: str = "dm",
             window_open: bool = True, account: str | None = None) -> tuple[str, str]:
        wa_chat_id = wa_chat_id or ("91" + _digits(10))
        expires = datetime.now(UTC) + (timedelta(hours=2) if window_open
                                       else -timedelta(minutes=1))
        with self.p.admin_engine.begin() as c:
            chat = str(c.execute(text(
                "INSERT INTO wa_chats (account_id, wa_chat_id, kind, "
                "service_window_expires_at, organization_id) VALUES (CAST(:a AS uuid), "
                ":w, :k, :e, CAST(:o AS uuid)) RETURNING id"),
                {"a": account or self.account, "w": wa_chat_id, "k": kind,
                 "e": expires, "o": self.org}).scalar_one())
        return chat, wa_chat_id

    def message(self, chat: str, *, sender: str | None = None, body: str = _TEXT,
                sent_at: datetime | None = None, received_at: datetime | None = None,
                account: str | None = None, pnid: str | None = None,
                event_id: str | None = None) -> tuple[str, str]:
        """One inbound message and its ``received`` ledger row. Returns
        ``(ledger row id, wamid)``."""
        wamid = f"wamid.in{uuid.uuid4().hex}"
        account = account or self.account
        if sender is None:
            sender = _one(self.p, "SELECT wa_chat_id FROM wa_chats WHERE id = CAST(:c AS uuid)",
                          c=chat).wa_chat_id
        sent = sent_at or datetime.now(UTC).replace(microsecond=0)
        with self.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO wa_messages (account_id, chat_id, wa_message_id, direction, "
                "sender, kind, body_text, sent_at, organization_id) VALUES "
                "(CAST(:a AS uuid), CAST(:c AS uuid), :w, 'in', CAST(:s AS jsonb), 'text', "
                ":b, :t, CAST(:o AS uuid))"),
                {"a": account, "c": chat, "w": wamid, "b": body, "t": sent, "o": self.org,
                 "s": json.dumps({"wa_id": sender, "name": "Meena"})})
            row = str(c.execute(text(
                "INSERT INTO wa_event (organization_id, account_id, event_id, kind, state, "
                "received_at) VALUES (CAST(:o AS uuid), CAST(:a AS uuid), :e, 'message', "
                "'received', COALESCE(CAST(:r AS timestamptz), now())) RETURNING id"),
                {"o": self.org, "a": account,
                 "e": event_id or f"{pnid or self.pnid}:{wamid}",
                 "r": received_at}).scalar_one())
        return row, wamid

    def task(self, *, category: str = "todo", archived: bool = False) -> str:
        return g.seed_task(self.p, self.org, _MEMBER, project=self.project,
                           lanes=self.lanes, category=category, archived=archived)


def _number(p: Any, org: str) -> tuple[str, str]:
    pnid = _digits()
    creds = json.dumps({"access_token": _TOKEN, "phone_number_id": pnid})
    with p.admin_engine.begin() as c:
        acct = str(c.execute(text(
            "INSERT INTO wa_accounts (owner_kind, user_id, phone_number, phone_number_id, "
            "waba_id, credentials_encrypted, provider, sync_status, organization_id, "
            "waba_verified_at) VALUES ('org', NULL, '+91 98765 43210', :p, :w, :cr, "
            "'cloud_api', 'live', CAST(:o AS uuid), now()) RETURNING id"),
            {"p": pnid, "w": _digits(), "cr": creds, "o": org}).scalar_one())
    return acct, pnid


def _ledger(p: Any, row: str) -> tuple[str, str | None]:
    r = _one(p, "SELECT state, error_code FROM wa_event WHERE id = CAST(:i AS uuid)", i=row)
    return r.state, r.error_code


def _tries(p: Any, row: str) -> int:
    return _one(p, "SELECT tries FROM wa_event WHERE id = CAST(:i AS uuid)", i=row).tries


def _tasks(p: Any, chat: str) -> list[Any]:
    return _all(p, "SELECT t.id::text AS id, t.title, t.description, t.created_by, "
                "t.project_id::text AS project_id, i.source, i.source_ref FROM pm_intake i "
                "JOIN pm_tasks t ON t.id = i.task_id WHERE i.source = 'whatsapp' "
                "AND i.source_ref = :c ORDER BY t.created_at", c=chat)


def _comments(p: Any, task: str) -> list[Any]:
    return _all(p, "SELECT body, meta, created_by FROM pm_activities "
                "WHERE task_id = CAST(:t AS uuid) AND type = 'comment' ORDER BY created_at",
                t=task)


def _chat_row(p: Any, chat: str) -> Any:
    return _one(p, "SELECT conversation_state, handover_task_id::text AS task, "
                "conversation_state_at, state_version FROM wa_chats "
                "WHERE id = CAST(:c AS uuid)", c=chat)


def _set_thread(p: Any, chat: str, *, state: str | None, task: str | None,
                at: datetime | None) -> None:
    _exec(p, "UPDATE wa_chats SET conversation_state = :s, handover_task_id = CAST(:t AS uuid), "
          "conversation_state_at = :a, state_version = 3 WHERE id = CAST(:c AS uuid)",
          s=state, t=task, a=at, c=chat)


def _assert_non_priv(app_eng) -> None:
    with app_eng.connect() as c:
        role = c.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles "
                              "WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], (
        "this suite connects as a SUPERUSER/BYPASSRLS role, so RLS is bypassed")


def _url(p: Any) -> str:
    return p.app_url.render_as_string(hide_password=False)


async def _consume(p: Any, org: str) -> dict:
    from gateway.routes.whatsapp import org_handover

    async with tenant_engine_scope(_url(p)):
        return await asyncio.wait_for(org_handover.consume_org(org), timeout=120)


def _run(p: Any, org: str) -> dict:
    return asyncio.run(_consume(p, org))


def _settle(p: Any) -> None:
    """End each open message row that an earlier test left, so no test reads
    the rows of another."""
    _exec(p, "UPDATE wa_event SET state = 'ignored', error_code = 'test_settled' "
          "WHERE kind = 'message' AND state IN ('received', 'running')")


@pytest.fixture()
def world(granted, monkeypatch, meta):
    p = granted
    _settle(p)
    _flag(monkeypatch, f"{p.org_a},{p.org_b}")
    a = W(p, p.org_a)
    a.setting()
    yield a
    _exec(p, "DELETE FROM org_settings WHERE key = :k", k=_KEY)
    _settle(p)


# ── wa-handover-rules ───────────────────────────────────────────────────────


def test_the_suite_runs_as_a_role_with_no_bypass(granted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    row = _one(granted, "SELECT indexdef FROM pg_indexes WHERE indexname = "
               "'idx_pm_intake_whatsapp_cap'")
    assert row is not None and "WHERE (source = 'whatsapp'::text)" in row.indexdef
    assert "organization_id, source_ref, created_at" in row.indexdef
    assert "SET lock_timeout" in _migration().read_text(encoding="utf-8")


def test_a_new_message_makes_one_task_and_sends_one_reply(world, meta):
    chat, phone = world.chat()
    sent = datetime.now(UTC).replace(microsecond=0) - timedelta(seconds=30)
    row, wamid = world.message(chat, sent_at=sent)

    with structlog.testing.capture_logs() as logs:
        counts = _run(world.p, world.org)

    assert counts["replies"] == 1, (counts, logs)
    assert _ledger(world.p, row) == ("done", None)
    [task] = _tasks(world.p, chat)
    assert task.project_id == world.project and task.created_by == "system:whatsapp"
    assert task.title == f"WhatsApp hand-over: thread {chat}"
    assert _TEXT not in task.title and _TEXT in task.description
    assert f"```text\n{_TEXT}\n```" in task.description
    assert "Meena" not in task.title
    state = _chat_row(world.p, chat)
    assert (state.conversation_state, state.task, state.state_version) == ("pending", task.id, 1)
    assert state.conversation_state_at == sent
    [payload] = meta["payloads"]
    assert payload["to"] == phone
    assert payload["text"]["body"] == "This is an automatic reply. A person will answer you."
    assert payload["text"]["preview_url"] is False
    out = _all(world.p, "SELECT body_text FROM wa_messages WHERE chat_id = CAST(:c AS uuid) "
               "AND direction = 'out'", c=chat)
    assert len(out) == 1
    # wa-handover-comment: nothing goes on the bus, and add_comment is never called.
    assert meta["events"] == [] and meta["add_comment"] == 0
    # wa-handover-logs
    shown = repr(logs)
    for secret in (_TEXT, phone, wamid, _TOKEN, "Meena"):
        assert secret not in shown, secret


def test_the_reply_text_of_the_org_replaces_the_default(world, meta):
    world.setting(reply="We got it. This is an automatic reply.")
    chat, _ = world.chat()
    world.message(chat)
    _run(world.p, world.org)
    [payload] = meta["payloads"]
    assert payload["text"]["body"] == "We got it. This is an automatic reply."


def test_a_message_on_a_held_thread_adds_one_comment_and_no_reply(world, meta):
    chat, _ = world.chat()
    world.message(chat)
    _run(world.p, world.org)
    [task] = _tasks(world.p, chat)
    _exec(world.p, "UPDATE wa_chats SET conversation_state = 'open' WHERE id = CAST(:c AS uuid)",
          c=chat)
    row, _ = world.message(chat, body="Second text with @everyone and #12")
    before = _one(world.p, "SELECT count(*) AS n FROM pm_notifications").n

    _run(world.p, world.org)

    assert _ledger(world.p, row) == ("done", None)
    [comment] = _comments(world.p, task.id)
    assert comment.created_by == "system:whatsapp"
    assert comment.meta["automation"] is True and comment.meta["via"] == "whatsapp"
    assert "```text\nSecond text with @everyone and #12\n```" in comment.body
    assert len(meta["payloads"]) == 1, "a held thread got a second reply"
    assert len(_tasks(world.p, chat)) == 1
    assert _one(world.p, "SELECT count(*) AS n FROM pm_notifications").n == before
    assert meta["add_comment"] == 0 and meta["events"] == []


def test_the_fiftieth_comment_is_the_last(world, meta):
    chat, _ = world.chat()
    world.message(chat)
    _run(world.p, world.org)
    [task] = _tasks(world.p, chat)
    _exec(world.p, "INSERT INTO pm_activities (organization_id, task_id, type, body, "
          "created_by) SELECT CAST(:o AS uuid), CAST(:t AS uuid), 'comment', 'x', "
          "'system:whatsapp' FROM generate_series(1, 50)", o=world.org, t=task.id)
    row, _ = world.message(chat)
    _run(world.p, world.org)
    assert _ledger(world.p, row) == ("ignored", "comment_cap")
    assert len(_comments(world.p, task.id)) == 50


def test_a_row_older_than_a_day_is_too_old(world, meta):
    chat, _ = world.chat()
    row, _ = world.message(chat, received_at=datetime.now(UTC) - timedelta(hours=25))
    _run(world.p, world.org)
    assert _ledger(world.p, row) == ("ignored", "too_old")
    assert _tasks(world.p, chat) == [] and meta["payloads"] == []


@pytest.mark.parametrize("kind", ["group", "broadcast"])
def test_a_chat_that_is_not_a_dm_opens_nothing(world, meta, kind):
    chat, _ = world.chat(kind=kind)
    row, _ = world.message(chat)
    _run(world.p, world.org)
    assert _ledger(world.p, row) == ("ignored", "not_dm")
    assert _tasks(world.p, chat) == [] and meta["payloads"] == []


def test_a_row_with_no_message_ends_no_message_ref(world, meta):
    chat, _ = world.chat()
    hashed, _ = world.message(chat, event_id=f"{world.pnid}:sha256:{'a' * 64}")
    missing, _ = world.message(chat, event_id=f"{world.pnid}:wamid.nothing{_digits()}")
    _run(world.p, world.org)
    assert _ledger(world.p, hashed) == ("ignored", "no_message_ref")
    assert _ledger(world.p, missing) == ("ignored", "no_message_ref")
    assert _tasks(world.p, chat) == [] and meta["payloads"] == []


def test_no_setting_opens_nothing(world, meta):
    _exec(world.p, "DELETE FROM org_settings WHERE key = :k AND organization_id = "
          "CAST(:o AS uuid)", k=_KEY, o=world.org)
    chat, _ = world.chat()
    row, _ = world.message(chat)
    _run(world.p, world.org)
    assert _ledger(world.p, row) == ("ignored", "no_setting")
    assert _tasks(world.p, chat) == [] and meta["payloads"] == []


@pytest.mark.parametrize(("change", "word"), [
    ("UPDATE pm_projects SET archived_at = now() WHERE id = CAST(:pid AS uuid)", "archived"),
    ("UPDATE pm_projects SET sealed_at = now() WHERE id = CAST(:pid AS uuid)", "sealed"),
    ("UPDATE pm_projects SET personal_owner = 'owner@wb5b-r8.test' "
     "WHERE id = CAST(:pid AS uuid)", "personal"),
    ("DELETE FROM pm_projects WHERE id = CAST(:pid AS uuid)", "missing"),
])
def test_the_project_is_checked_again_at_capture_time(world, meta, change, word):
    chat, _ = world.chat()
    row, _ = world.message(chat)
    _exec(world.p, change, pid=world.project)
    _run(world.p, world.org)
    assert _ledger(world.p, row) == ("ignored", f"project_{word}")
    assert _tasks(world.p, chat) == [] and meta["payloads"] == []


def test_the_daily_cap_counts_the_captures_of_one_number(world, meta, monkeypatch):
    from gateway.routes.whatsapp import org_handover

    monkeypatch.setattr(org_handover, "DAILY_CAP", 2)
    chats = [world.chat()[0] for _ in range(3)]
    rows = [world.message(c)[0] for c in chats]
    other_account, other_pnid = _number(world.p, world.org)
    other_chat, _ = world.chat(account=other_account)
    other_row, _ = world.message(other_chat, account=other_account, pnid=other_pnid)

    _run(world.p, world.org)

    assert [_ledger(world.p, r) for r in rows] == [
        ("done", None), ("done", None), ("ignored", "daily_cap")]
    assert _ledger(world.p, other_row) == ("done", None), "another number has its own cap"
    assert len(meta["payloads"]) == 3


@pytest.mark.parametrize("key", ["US.1234567890123456", "1234567890"])
def test_a_chat_with_no_phone_gets_a_task_and_no_reply(world, meta, key):
    """A chat that keys on a business-scoped user id has an empty sender id.
    A numeric user id fails the second test."""
    chat, _ = world.chat(wa_chat_id=key)
    row, _ = world.message(chat, sender="")
    _run(world.p, world.org)
    assert _ledger(world.p, row) == ("done", "no_phone")
    assert len(_tasks(world.p, chat)) == 1
    assert _chat_row(world.p, chat).conversation_state == "pending"
    assert meta["payloads"] == []


def test_a_closed_window_keeps_the_task_and_sends_nothing(world, meta):
    chat, _ = world.chat(window_open=False)
    row, _ = world.message(chat)
    _run(world.p, world.org)
    assert _ledger(world.p, row) == ("failed", "window_closed")
    assert len(_tasks(world.p, chat)) == 1 and meta["payloads"] == []


# ── wa-handover-late ────────────────────────────────────────────────────────


@pytest.mark.parametrize("state", ["resolved", None])
def test_a_late_message_comments_on_the_task_and_opens_nothing(world, meta, state):
    """After a resolve, and after a hand back (state NULL, the task id stays)."""
    chat, _ = world.chat()
    task = world.task()
    acted = datetime.now(UTC)
    _set_thread(world.p, chat, state=state, task=task, at=acted)
    row, _ = world.message(chat, sent_at=acted.replace(microsecond=0) - timedelta(seconds=5))

    _run(world.p, world.org)

    assert _ledger(world.p, row) == ("done", "late")
    assert len(_comments(world.p, task)) == 1
    assert _tasks(world.p, chat) == [] and meta["payloads"] == []
    assert _chat_row(world.p, chat).conversation_state == state


def test_a_message_in_the_same_second_as_the_act_is_not_late(world, meta):
    chat, _ = world.chat()
    task = world.task()
    acted = datetime.now(UTC).replace(microsecond=654321)
    _set_thread(world.p, chat, state="resolved", task=task, at=acted)
    row, _ = world.message(chat, sent_at=acted.replace(microsecond=0))

    _run(world.p, world.org)

    assert _ledger(world.p, row) == ("done", None)
    [new] = _tasks(world.p, chat)
    assert new.id != task
    assert len(meta["payloads"]) == 1
    state = _chat_row(world.p, chat)
    assert (state.conversation_state, state.task, state.state_version) == ("pending", new.id, 4)


def test_a_late_message_whose_task_is_gone_opens_nothing(world, meta):
    chat, _ = world.chat()
    acted = datetime.now(UTC)
    _set_thread(world.p, chat, state="resolved", task=None, at=acted)
    row, _ = world.message(chat, sent_at=acted.replace(microsecond=0) - timedelta(seconds=5))
    _run(world.p, world.org)
    assert _ledger(world.p, row) == ("ignored", "late")
    assert _tasks(world.p, chat) == [] and meta["payloads"] == []


# ── wa-handover-lost ────────────────────────────────────────────────────────


@pytest.mark.parametrize("loss", ["deleted", "archived", "done", "cancelled"])
@pytest.mark.parametrize("state", ["pending", "open"])
def test_a_lost_task_opens_a_new_hand_over(world, meta, loss, state):
    chat, _ = world.chat()
    task = world.task(category=loss if loss in ("done", "cancelled") else "todo",
                      archived=loss == "archived")
    _set_thread(world.p, chat, state=state, task=task,
                at=datetime.now(UTC) - timedelta(hours=1))
    if loss == "deleted":
        _exec(world.p, "DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=task)
        assert _chat_row(world.p, chat).task is None  # ON DELETE SET NULL
    row, _ = world.message(chat)

    _run(world.p, world.org)

    assert _ledger(world.p, row) == ("done", None)
    [new] = _tasks(world.p, chat)
    assert new.id != task and len(meta["payloads"]) == 1
    assert _chat_row(world.p, chat).task == new.id


# ── wa-handover-merged ──────────────────────────────────────────────────────


def _merge(p: Any, stub: str, target: str) -> None:
    _exec(p, "UPDATE pm_tasks SET archived_at = now(), merged_into_task_id = CAST(:t AS uuid) "
          "WHERE id = CAST(:s AS uuid)", s=stub, t=target)


def test_a_merged_task_takes_the_comment_and_the_key(world, meta):
    chat, _ = world.chat()
    stub, target = world.task(), world.task()
    _merge(world.p, stub, target)
    _set_thread(world.p, chat, state="pending", task=stub,
                at=datetime.now(UTC) - timedelta(hours=1))
    row, _ = world.message(chat)

    _run(world.p, world.org)

    assert _ledger(world.p, row) == ("done", None)
    assert len(_comments(world.p, target)) == 1 and _comments(world.p, stub) == []
    state = _chat_row(world.p, chat)
    assert (state.conversation_state, state.task, state.state_version) == (
        "pending", target, 3), "the move changes no state and no version"
    assert meta["payloads"] == [] and _tasks(world.p, chat) == []


def test_a_stub_whose_target_was_deleted_is_lost(world, meta):
    chat, _ = world.chat()
    stub, target = world.task(), world.task()
    _merge(world.p, stub, target)
    _set_thread(world.p, chat, state="open", task=stub,
                at=datetime.now(UTC) - timedelta(hours=1))
    _exec(world.p, "DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=target)
    row, _ = world.message(chat)

    _run(world.p, world.org)

    assert _ledger(world.p, row) == ("done", None)
    [new] = _tasks(world.p, chat)
    assert new.id not in (stub, target) and len(meta["payloads"]) == 1


# ── wa-handover-once ────────────────────────────────────────────────────────


def test_twenty_messages_at_once_make_one_task_and_one_reply(world, meta):
    chat, _ = world.chat()
    rows = [world.message(chat)[0] for _ in range(20)]
    _run(world.p, world.org)
    assert [_ledger(world.p, r)[0] for r in rows] == ["done"] * 20
    [task] = _tasks(world.p, chat)
    assert len(_comments(world.p, task.id)) == 19
    assert len(meta["payloads"]) == 1


def _sign(raw: bytes) -> str:
    return "sha256=" + hmac.new(_SECRET.encode(), raw, hashlib.sha256).hexdigest()


def _message_body(pnid: str, wamid: str, sender: str) -> bytes:
    return json.dumps({"object": "whatsapp_business_account", "entry": [{
        "id": "1", "changes": [{"field": "messages", "value": {
            "metadata": {"display_phone_number": "910000000001", "phone_number_id": pnid},
            "contacts": [{"profile": {"name": "Meena"}, "wa_id": sender}],
            "messages": [{"from": sender, "id": wamid, "timestamp": str(int(time.time())),
                          "type": "text", "text": {"body": _TEXT}}]}}]}]}).encode("utf-8")


async def _post_bound(raw: bytes) -> httpx.Response:
    from gateway.routes.whatsapp.transport.webhook import receive_webhook

    app = FastAPI()
    app.post("/whatsapp/webhook")(receive_webhook)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://gateway.test") as client:
        return await client.post("/whatsapp/webhook", content=raw, headers={
            "Content-Type": "application/json", "X-Hub-Signature-256": _sign(raw)})


def test_two_sweeps_at_once_and_a_replay_add_nothing_twice(world, meta):
    """The REAL webhook, twice with one payload. Then two sweeps at once, on
    two real connections, and one more after them."""
    from gateway.routes.whatsapp import org_handover

    sender = "91" + _digits(10)
    raw = _message_body(world.pnid, f"wamid.real{uuid.uuid4().hex}", sender)

    async def go() -> list:
        async with tenant_engine_scope(_url(world.p)):
            assert (await _post_bound(raw)).status_code == 200
            assert (await _post_bound(raw)).status_code == 200
            out = await asyncio.wait_for(asyncio.gather(
                org_handover.consume_org(world.org), org_handover.consume_org(world.org)),
                timeout=120)
            assert (await _post_bound(raw)).status_code == 200
            out.append(await org_handover.consume_org(world.org))
            return out

    asyncio.run(go())

    chat = _one(world.p, "SELECT id::text AS id FROM wa_chats WHERE account_id = "
                "CAST(:a AS uuid) AND wa_chat_id = :w", a=world.account, w=sender).id
    [task] = _tasks(world.p, chat)
    assert _comments(world.p, task.id) == []
    assert len(meta["payloads"]) == 1
    ledger = _all(world.p, "SELECT state, error_code FROM wa_event WHERE account_id = "
                  "CAST(:a AS uuid) AND kind = 'message'", a=world.account)
    assert [(r.state, r.error_code) for r in ledger] == [("done", None)]


def test_a_cancel_during_the_send_never_sends_again(world, meta):
    """A shutdown cuts the pass while Meta answers. The row stays running, a
    second pass sends nothing, and the stale rule ends it reply_unsure."""
    from gateway.routes.whatsapp import org_handover

    chat, _ = world.chat()
    row, _ = world.message(chat)
    hold: dict = {}

    async def _cut(_payload) -> None:
        hold["task"].cancel()
        await asyncio.sleep(10)

    meta["before"] = _cut

    async def go() -> None:
        async with tenant_engine_scope(_url(world.p)):
            hold["task"] = asyncio.create_task(org_handover.consume_org(world.org))
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(hold["task"], timeout=60)
            meta["before"] = None
            await org_handover.consume_org(world.org)

    asyncio.run(go())
    assert _ledger(world.p, row) == ("running", "reply_due")
    assert len(meta["payloads"]) == 1
    assert len(_tasks(world.p, chat)) == 1

    _exec(world.p, "UPDATE wa_event SET updated_at = now() - interval '16 minutes' "
          "WHERE id = CAST(:i AS uuid)", i=row)
    _run(world.p, world.org)
    assert _ledger(world.p, row) == ("failed", "reply_unsure")
    assert len(meta["payloads"]) == 1, "the stale rule sent again"


def test_the_stale_rule_spares_a_young_claim(world, meta):
    chat, _ = world.chat()
    row, _ = world.message(chat)
    _exec(world.p, "UPDATE wa_event SET state = 'running', error_code = 'reply_due', "
          "updated_at = now() - interval '5 minutes' WHERE id = CAST(:i AS uuid)", i=row)
    _run(world.p, world.org)
    assert _ledger(world.p, row) == ("running", "reply_due")
    assert meta["payloads"] == [] and _tasks(world.p, chat) == []


# ── wa-handover-tenant ──────────────────────────────────────────────────────


def test_the_sweep_of_org_b_never_claims_a_row_of_org_a(world, meta):
    b = W(world.p, world.p.org_b)
    b.setting()
    chat_a, _ = world.chat()
    row_a, _ = world.message(chat_a)

    counts = _run(world.p, world.p.org_b)

    assert counts["rows"] == 0
    assert _ledger(world.p, row_a) == ("received", None)
    assert meta["payloads"] == []


def test_org_b_cannot_read_or_move_a_thread_of_org_a(world, meta, app_engine):  # noqa: F811
    chat_a, _ = world.chat()
    row_a, _ = world.message(chat_a)
    with app_engine.connect() as c, c.begin():
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": world.p.org_b})
        assert c.execute(text("SELECT id FROM wa_chats WHERE id = CAST(:c AS uuid)"),
                         {"c": chat_a}).first() is None
        moved = c.execute(text("UPDATE wa_chats SET conversation_state = 'resolved' "
                               "WHERE id = CAST(:c AS uuid)"), {"c": chat_a}).rowcount
        ended = c.execute(text("UPDATE wa_event SET state = 'done' "
                               "WHERE id = CAST(:i AS uuid)"), {"i": row_a}).rowcount
    assert (moved, ended) == (0, 0)
    assert _chat_row(world.p, chat_a).conversation_state is None


# ── wa-handover-dark ────────────────────────────────────────────────────────


def test_with_the_flag_off_the_consumer_does_nothing(world, meta, monkeypatch):
    from gateway.routes.whatsapp import org_events, org_handover

    chat, _ = world.chat()
    row, _ = world.message(chat)
    _flag(monkeypatch, "")

    async def _no_read():
        raise AssertionError("a dark consumer read the org list")

    monkeypatch.setattr(org_events, "_organization_ids", _no_read)

    async def go() -> tuple:
        async with tenant_engine_scope(_url(world.p)):
            return (await org_handover.consume_once(),
                    await org_handover.consume_org(world.org))

    total, counts = asyncio.run(go())
    assert total == 0 and counts["rows"] == 0
    assert _ledger(world.p, row) == ("received", None)
    assert _tasks(world.p, chat) == [] and meta["payloads"] == []


def test_the_flag_of_another_org_leaves_this_org_alone(world, meta, monkeypatch):
    from gateway.routes.whatsapp import org_handover

    chat, _ = world.chat()
    row, _ = world.message(chat)
    _flag(monkeypatch, world.p.org_b)

    async def go() -> int:
        async with tenant_engine_scope(_url(world.p)):
            return await org_handover.consume_once()

    asyncio.run(go())
    assert _ledger(world.p, row) == ("received", None)
    assert meta["payloads"] == []


def test_consume_once_takes_each_org_of_the_flag(world, meta):
    from gateway.routes.whatsapp import org_handover

    chat, _ = world.chat()
    row, _ = world.message(chat)

    async def go() -> int:
        async with tenant_engine_scope(_url(world.p)):
            return await org_handover.consume_once()

    assert asyncio.run(go()) >= 1
    assert _ledger(world.p, row) == ("done", None)


# ── wa-handover-poison ──────────────────────────────────────────────────────


def test_a_poison_row_ends_on_the_third_try_and_blocks_nothing(world, meta, monkeypatch):
    from gateway.routes.projects import intake
    from gateway.routes.whatsapp import org_handover

    monkeypatch.setattr(org_handover, "PASS_LIMIT", 1)
    poison_chat, _ = world.chat()
    poison, _ = world.message(poison_chat, received_at=datetime.now(UTC) - timedelta(minutes=5))
    good_chat, _ = world.chat()
    good, _ = world.message(good_chat)
    real = intake.capture_task_in

    async def _boom(db, **kw):
        if kw.get("source_ref") == poison_chat:
            raise RuntimeError("a poison row")
        return await real(db, **kw)

    monkeypatch.setattr(intake, "capture_task_in", _boom)

    for tries in (1, 2):
        _run(world.p, world.org)
        assert (_ledger(world.p, poison), _tries(world.p, poison)) == (("received", None), tries)
    _run(world.p, world.org)
    assert (_ledger(world.p, poison), _tries(world.p, poison)) == (
        ("failed", "consumer_error"), 3)
    assert _tasks(world.p, poison_chat) == []
    assert _chat_row(world.p, poison_chat).conversation_state is None, "the try rolled back"

    _run(world.p, world.org)
    assert _ledger(world.p, good) == ("done", None)
    assert len(meta["payloads"]) == 1


# ── wa-handover-pool ────────────────────────────────────────────────────────


def test_the_hand_over_completes_on_a_pool_of_one_connection(world, meta, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "db_pool_size", 1, raising=False)
    monkeypatch.setattr(s, "db_max_overflow", 0, raising=False)
    monkeypatch.setattr(s, "db_pool_timeout", 10, raising=False)
    chat, _ = world.chat()
    row, _ = world.message(chat)
    second, _ = world.message(chat)

    async def go() -> dict:
        from acb_common.db import get_engine
        from gateway.routes.whatsapp import org_handover

        async with tenant_engine_scope(_url(world.p)):
            assert get_engine().pool.size() == 1
            return await asyncio.wait_for(org_handover.consume_org(world.org), timeout=60)

    counts = asyncio.run(go())
    assert counts["failed"] == 0
    assert _ledger(world.p, row) == ("done", None) and _ledger(world.p, second) == ("done", None)
    out = _all(world.p, "SELECT 1 FROM wa_messages WHERE chat_id = CAST(:c AS uuid) "
               "AND direction = 'out'", c=chat)
    assert len(meta["payloads"]) == 1 and len(out) == 1


async def _waiters(p: Any) -> int:
    with p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted "
            "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"
        )).scalar_one()


def test_a_send_on_another_account_records_while_the_consumer_waits(world, meta, monkeypatch):
    """The test holds the outbound lock of account A. The consumer sends on
    A and waits on the lock (``pg_locks``). A send on account B still reads
    and records on a pool of two connections. Then the lock goes, and the
    consumer records its replies."""
    from gateway.db import bind_tenant, release_tenant
    from gateway.routes.whatsapp import org_events, org_handover
    from gateway.routes.whatsapp.org_send import send_from_org_number

    s = get_settings()
    monkeypatch.setattr(s, "db_pool_size", 2, raising=False)
    monkeypatch.setattr(s, "db_max_overflow", 0, raising=False)
    monkeypatch.setattr(s, "db_pool_timeout", 10, raising=False)
    chats = [world.chat()[0] for _ in range(3)]
    rows = [world.message(c)[0] for c in chats]
    other_account, _ = _number(world.p, world.org)
    other_chat, _ = world.chat(account=other_account)
    key = org_events.outbound_lock_key(world.account)

    async def go() -> Any:
        # The holder is a superuser link of the test, not a session of the
        # send. It opens with no `with` block, so the session scan of
        # test_wa_send_function.py reads the send below as outside a session.
        holder = world.p.admin_engine.connect()
        try:
            holder.execute(text("SELECT pg_advisory_lock(hashtextextended(:k, 0))"), {"k": key})
            try:
                async with tenant_engine_scope(_url(world.p)):
                    task = asyncio.create_task(org_handover.consume_org(world.org))
                    deadline = time.monotonic() + 60  # a hang guard, not a budget
                    while not await _waiters(world.p):
                        assert time.monotonic() < deadline and not task.done(), (
                            "the consumer never waited on the lock")
                        await asyncio.sleep(0.05)
                    token = bind_tenant(world.org)
                    try:
                        other = await asyncio.wait_for(
                            send_from_org_number(chat_id=other_chat, text="Your order ships."),
                            timeout=60)
                    finally:
                        release_tenant(token)
                    holder.execute(text("SELECT pg_advisory_unlock(hashtextextended(:k, 0))"),
                                   {"k": key})
                    await asyncio.wait_for(task, timeout=120)
                    return other
            finally:
                holder.execute(text("SELECT pg_advisory_unlock_all()"))
                holder.commit()
        finally:
            holder.close()

    other = asyncio.run(go())
    assert (other.sent, other.recorded, other.reason) == (True, True, None)
    assert [_ledger(world.p, r) for r in rows] == [("done", None)] * 3
    out = _all(world.p, "SELECT 1 FROM wa_messages WHERE account_id = CAST(:a AS uuid) "
               "AND direction = 'out'", a=world.account)
    assert len(out) == 3


# ── The repair of part 1: the overlap, the stale list, the finish, the logs ──
#
# Each concurrency case below runs on two real connections. The overlap is
# forced by a gate in the code path, and never by a sleep. The gate holds the
# first row until the second row reaches the same point (the rule is gone) or
# waits on a lock in Postgres (the rule holds). A poll with a deadline reads
# `pg_stat_activity`. The deadline is a hang guard, not a budget.


def _event_row(p: Any, row: str) -> Any:
    """The ledger row as ``open_message_events`` returns it."""
    return _one(p, "SELECT id, account_id, event_id, received_at FROM wa_event "
                "WHERE id = CAST(:i AS uuid)", i=row)


def _lock_waiters(p: Any) -> int:
    with p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
            "AND datname = current_database()")).scalar_one()


def _gate(p: Any, real: Any) -> tuple[Any, dict]:
    """A wrapper of *real* that holds the first caller until a second caller
    arrives or a session waits on a lock."""
    seen: dict = {"arrived": 0, "waited": False}

    async def gated(*a: Any, **k: Any) -> Any:
        seen["arrived"] += 1
        deadline = time.monotonic() + 60  # a hang guard, not a budget
        while seen["arrived"] < 2:
            if _lock_waiters(p):
                seen["waited"] = True
                break
            assert time.monotonic() < deadline, "no overlap: the second row never came"
            await asyncio.sleep(0.02)
        return await real(*a, **k)

    return gated, seen


async def _handle_and_send(org: str, row: Any) -> Any:
    """One row as ``consume_org`` handles it: the transaction, then the send."""
    from gateway.db import bind_tenant, release_tenant
    from gateway.routes.whatsapp import org_handover

    token = bind_tenant(org)
    try:
        reply = await org_handover.handle_row(org, row)
        if reply is not None:
            await org_handover._send_reply(reply)
        return reply
    finally:
        release_tenant(token)


def _overlap(p: Any, org: str, rows: list[Any]) -> list[Any]:
    async def go() -> list[Any]:
        async with tenant_engine_scope(_url(p)):
            return await asyncio.wait_for(asyncio.gather(
                *(_handle_and_send(org, r) for r in rows)), timeout=120)
    return asyncio.run(go())


def test_two_rows_of_one_new_chat_at_once_make_one_task_and_one_reply(
        world, meta, monkeypatch):
    """F1: the chat lock. Two DIFFERENT ledger rows of one new chat, on two
    connections at once. The second row waits on the chat row, then reads
    the claim of the first and comments."""
    from gateway.routes.whatsapp import org_handover

    chat, _ = world.chat()
    first, _ = world.message(chat)
    second, _ = world.message(chat, body="A second text of the same thread.")
    gated, seen = _gate(world.p, org_handover.load_setting)
    monkeypatch.setattr(org_handover, "load_setting", gated)

    replies = _overlap(world.p, world.org,
                       [_event_row(world.p, first), _event_row(world.p, second)])

    [task] = _tasks(world.p, chat)
    assert len(meta["payloads"]) == 1, "two rows of one chat sent two replies"
    assert sum(r is not None for r in replies) == 1
    assert {_ledger(world.p, first), _ledger(world.p, second)} == {("done", None)}
    assert len(_comments(world.p, task.id)) == 1
    assert seen["waited"] and seen["arrived"] == 1, seen


def test_two_chats_under_a_cap_of_one_make_one_task(world, meta, monkeypatch):
    """F4: the capture lock. Two chats of one number, with a daily cap of 1, on
    two connections at once. The second waits on the capture lock, then
    counts the first capture."""
    from gateway.routes.projects import intake
    from gateway.routes.whatsapp import org_handover

    monkeypatch.setattr(org_handover, "DAILY_CAP", 1)
    chats = [world.chat()[0] for _ in range(2)]
    rows = [world.message(c)[0] for c in chats]
    gated, seen = _gate(world.p, intake.capture_task_in)
    monkeypatch.setattr(intake, "capture_task_in", gated)

    _overlap(world.p, world.org, [_event_row(world.p, r) for r in rows])

    assert sum(len(_tasks(world.p, c)) for c in chats) == 1, "two processes passed the cap"
    assert sorted(_ledger(world.p, r) for r in rows) == [
        ("done", None), ("ignored", "daily_cap")]
    assert len(meta["payloads"]) == 1
    assert seen["waited"] and seen["arrived"] == 1, seen


def test_a_stale_row_list_after_the_task_closed_makes_no_second_task(
        world, meta, monkeypatch):
    """F2: the claim is the first write. A sweep that read the row before
    another sweep took it, and runs after the task closed, claims nothing."""
    from gateway.routes.whatsapp import org_events

    chat, _ = world.chat()
    row, _ = world.message(chat)
    stale = _event_row(world.p, row)
    _run(world.p, world.org)
    [task] = _tasks(world.p, chat)
    _exec(world.p, "UPDATE pm_tasks SET status_id = CAST(:s AS uuid) WHERE id = CAST(:t AS uuid)",
          s=world.lanes["done"], t=task.id)

    async def _stale_list(db, limit):
        return [stale]

    monkeypatch.setattr(org_events, "open_message_events", _stale_list)
    counts = _run(world.p, world.org)

    assert counts["replies"] == 0, counts
    assert [t.id for t in _tasks(world.p, chat)] == [task.id]
    assert len(meta["payloads"]) == 1, "a stale row list sent a second reply"
    assert _ledger(world.p, row) == ("done", None)
    assert _chat_row(world.p, chat).task == task.id


def test_a_late_finish_never_overwrites_the_stale_end(world, meta):
    """F3: the final UPDATE matches only running with reply_due. The stale rule
    ends the row during the send, and the finish then leaves it."""
    from gateway.db import tenant_session
    from gateway.routes.whatsapp import org_events

    chat, _ = world.chat()
    row, _ = world.message(chat)

    async def _stale_end(_payload) -> None:
        _exec(world.p, "UPDATE wa_event SET state = 'failed', error_code = 'reply_unsure' "
              "WHERE id = CAST(:i AS uuid)", i=row)

    meta["before"] = _stale_end
    _run(world.p, world.org)
    assert _ledger(world.p, row) == ("failed", "reply_unsure")
    assert len(meta["payloads"]) == 1

    other_chat, _ = world.chat()
    received, _ = world.message(other_chat)

    async def go() -> list[bool]:
        async with tenant_engine_scope(_url(world.p)), tenant_session(world.org) as db:
            return [await org_events.finish_reply(db, row, "done", None),
                    await org_events.finish_reply(db, received, "done", None)]

    assert asyncio.run(go()) == [False, False]
    assert _ledger(world.p, row) == ("failed", "reply_unsure")
    assert _ledger(world.p, received) == ("received", None)


def test_a_fault_in_the_final_session_never_stops_the_pass(world, meta, monkeypatch):
    """Review P2: the finish of row 1 raises. The pass goes on with row 2, and
    no pass sends row 1 again."""
    from gateway.routes.whatsapp import org_events

    chats = [world.chat()[0] for _ in range(2)]
    rows = [world.message(c)[0] for c in chats]
    real = org_events.finish_reply

    async def _finish(db, event_pk, state, code):
        if event_pk == rows[0]:
            raise RuntimeError("the final session failed")
        return await real(db, event_pk, state, code)

    monkeypatch.setattr(org_events, "finish_reply", _finish)
    with structlog.testing.capture_logs() as logs:
        counts = _run(world.p, world.org)

    assert counts["failed"] == 0, counts
    assert _ledger(world.p, rows[0]) == ("running", "reply_due")
    assert _ledger(world.p, rows[1]) == ("done", None)
    assert len(meta["payloads"]) == 2
    [line] = [x for x in logs if x["event"] == "whatsapp.handover.finish_failed"]
    assert line["error_class"] == "RuntimeError" and line["ledger_row"] == rows[0]

    monkeypatch.setattr(org_events, "finish_reply", real)
    _run(world.p, world.org)
    assert len(meta["payloads"]) == 2, "a row whose finish failed was sent again"


def test_a_direct_call_on_a_dark_org_writes_nothing(world, meta, monkeypatch):
    """F5: the flag check of consume_org. A direct call with the flag off, or
    with the flag of another org only, writes nothing, the stale UPDATE too."""
    chat, _ = world.chat()
    row, _ = world.message(chat)
    old_chat, _ = world.chat()
    claimed, _ = world.message(old_chat)
    _exec(world.p, "UPDATE wa_event SET state = 'running', error_code = 'reply_due', "
          "updated_at = now() - interval '16 minutes' WHERE id = CAST(:i AS uuid)", i=claimed)
    before = _all(world.p, "SELECT id::text, state, error_code, tries, updated_at FROM wa_event "
                  "WHERE id IN (CAST(:a AS uuid), CAST(:b AS uuid)) ORDER BY id",
                  a=row, b=claimed)

    for value in ("", world.p.org_b):
        _flag(monkeypatch, value)
        counts = _run(world.p, world.org)
        assert counts == {"rows": 0, "replies": 0, "failed": 0, "stale": 0}, (value, counts)

    after = _all(world.p, "SELECT id::text, state, error_code, tries, updated_at FROM wa_event "
                 "WHERE id IN (CAST(:a AS uuid), CAST(:b AS uuid)) ORDER BY id",
                 a=row, b=claimed)
    assert after == before, "a dark org got a write"
    assert _tasks(world.p, chat) == [] and meta["payloads"] == []


def test_an_outbound_message_never_opens_a_hand_over(world, meta):
    """F5: the direction filter. A ledger row that names the wamid of an
    outbound message finds no message."""
    chat, _ = world.chat()
    row, wamid = world.message(chat)
    _exec(world.p, "UPDATE wa_messages SET direction = 'out' WHERE wa_message_id = :w", w=wamid)
    _run(world.p, world.org)
    assert _ledger(world.p, row) == ("ignored", "no_message_ref")
    assert _tasks(world.p, chat) == [] and meta["payloads"] == []


class _LeakyError(RuntimeError):
    """An error whose message holds what no log line may hold, as the message
    of a SQLAlchemy error holds the parameters of its statement."""


@pytest.mark.parametrize("path", ["row", "try", "send", "finish", "stale", "org", "loop"])
def test_no_error_path_logs_the_text_of_the_error(world, meta, monkeypatch, path):
    """F3b: each error path of the consumer logs the error class only."""
    from gateway.routes.projects import intake
    from gateway.routes.whatsapp import org_events, org_handover, org_send

    chat, phone = world.chat()
    _row, wamid = world.message(chat)
    secrets = (_TEXT, phone, wamid, _TOKEN, "Meena")
    leaky = _LeakyError(f"[parameters: text={_TEXT!r} to={phone} wamid={wamid} "
                        f"token={_TOKEN} name=Meena]")

    async def _raise(*a: Any, **k: Any) -> Any:
        raise leaky

    expected = {
        "row": "whatsapp.handover.row_failed",
        "try": "whatsapp.handover.try_not_counted",
        "send": "whatsapp.handover.send_raised",
        "finish": "whatsapp.handover.finish_failed",
        "stale": "whatsapp.handover.org_failed",
        "org": "whatsapp.handover.org_failed",
        "loop": "whatsapp.handover.pass_failed",
    }[path]
    if path in ("row", "try"):
        monkeypatch.setattr(intake, "capture_task_in", _raise)
    if path == "try":
        monkeypatch.setattr(org_events, "note_consumer_error", _raise)
    if path == "send":
        monkeypatch.setattr(org_send, "send_from_org_number", _raise)
    if path == "finish":
        monkeypatch.setattr(org_events, "finish_reply", _raise)
    if path == "stale":
        monkeypatch.setattr(org_events, "end_stale_replies", _raise)
    if path == "org":
        monkeypatch.setattr(org_events, "open_message_events", _raise)
    if path == "loop":
        monkeypatch.setattr(org_handover, "consume_once", _raise)

    async def go(logs: list) -> None:
        async with tenant_engine_scope(_url(world.p)):
            if path in ("row", "try", "send", "finish"):
                await asyncio.wait_for(org_handover.consume_org(world.org), timeout=60)
            elif path in ("stale", "org"):
                await asyncio.wait_for(org_handover.consume_once(), timeout=60)
            else:
                loop = asyncio.create_task(org_handover._consumer_loop())
                deadline = time.monotonic() + 60  # a hang guard, not a budget
                try:
                    while not any(x["event"] == expected for x in logs):
                        assert time.monotonic() < deadline and not loop.done()
                        await asyncio.sleep(0.02)
                finally:
                    loop.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await loop

    with structlog.testing.capture_logs() as logs:
        asyncio.run(go(logs))

    hits = [x for x in logs if x["event"] == expected]
    assert hits and all(x["error_class"] == "_LeakyError" for x in hits), logs
    shown = repr(logs)
    for secret in secrets:
        assert secret not in shown, (path, secret)
