"""R8 — EMR-1 (task 4678): the chat's "urgent" list reads thread state, on a
REAL Postgres.

Owner, 2026-12-01: the chat listed a leave request as open 23 hours after the
member replied. ``find_priority(kind="urgent")`` is ``find_urgent``, a keyword
search through ``GET /email/messages``. The route did not read the thread, so
the list could not know about the reply.

Each test runs as the NON-privileged app role under FORCE ROW LEVEL SECURITY,
through the real route function.

* An "urgent" inbound mail with a later sent reply (status AWAITING) leaves the
  list that ``unanswered`` asks for. A NEEDS_REPLY thread stays.
* A mail with the status AWAITING and NO later reply stays. The stored status
  can read AWAITING before any reply (the side note of task 4678), so the
  filter reads the sent mail, not the status.
* Every row carries ``reply_status`` and ``answered_later``.
* The status of another mailbox, with the same thread id, never reaches the
  row of this mailbox.
* ``find_priority(kind="urgent")`` of the chat, over the real route, omits the
  answered mail and marks "needs reply".

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_urgent_thread_state_r8.py -v -rs
"""

from __future__ import annotations

import importlib.util
import inspect
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from sqlalchemy import text

from tests.unit.test_email_keep_separate import _account, _as_member, _assert_non_priv
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ME = f"emr1-me-{TAG}@emr1.test"
OTHER = f"emr1-other-{TAG}@emr1.test"
_QUERY = "urgent OR deadline OR ASAP OR action required OR by EOD"
_AGENT = (Path(__file__).resolve().parents[2]
          / "apps" / "agents" / "agent-email-assistant" / "agents.py")


def _direct(fn: Any, **given: Any) -> Any:
    """Call a route function with each unnamed argument at its default."""
    kwargs: dict[str, Any] = {}
    for name, param in inspect.signature(fn).parameters.items():
        if name in given:
            kwargs[name] = given[name]
        elif param.default is not inspect.Parameter.empty:
            kwargs[name] = getattr(param.default, "default", param.default)
    return fn(**kwargs)


def _user(email: str, org: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:email"]))


def _mail(c: Any, *, box: str, org: str, thread: str, folder: str, subject: str,
          at: datetime) -> str:
    return str(c.execute(text(
        "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
        "folder, from_address, to_addresses, subject, body_text, snippet, "
        "received_at, organization_id) VALUES (CAST(:a AS uuid), :p, :t, :f, "
        "CAST(:fr AS jsonb), CAST('[]' AS jsonb), :s, :s, :s, :r, CAST(:o AS uuid)) "
        "RETURNING id"),
        {"a": box, "p": f"emr1-{uuid.uuid4().hex[:10]}", "t": thread, "f": folder,
         "fr": json.dumps({"name": "Asha", "email": "asha@vendor.test"}
                          if folder != "sent" else {"name": "Me", "email": ME}),
         "s": subject, "r": at, "o": org}).scalar_one())


def _status(c: Any, *, box: str, org: str, thread: str, status: str, last: str) -> None:
    c.execute(text(
        "INSERT INTO email_thread_status (account_id, thread_id, status, "
        "last_message_id, last_message_at, reason, organization_id) VALUES "
        "(CAST(:a AS uuid), :t, :s, CAST(:m AS uuid), now(), 'seed', CAST(:o AS uuid))"),
        {"a": box, "t": thread, "s": status, "m": last, "o": org})


@pytest.fixture
def world(promoted, app_engine):  # noqa: F811 — fixtures
    _assert_non_priv(app_engine)
    p = promoted
    box = _account(p.admin_engine, org=p.org_a, owner=ME)
    other = _account(p.admin_engine, org=p.org_a, owner=OTHER)
    t_answered, t_open, t_mislabelled = (f"{k}-{TAG}" for k in ("ans", "open", "mis"))
    ids: dict[str, str] = {}
    # Read the clock when the fixture seeds, never at import (task 4647): CI
    # can run a file 30 minutes after import.
    now = datetime.now(UTC)
    with p.admin_engine.begin() as c:
        # The leave request: inbound, then the member's reply a day later.
        ids["answered"] = _mail(c, box=box, org=p.org_a, thread=t_answered,
                                folder="inbox", subject="Urgent: leave request",
                                at=now - timedelta(days=2))
        ids["reply"] = _mail(c, box=box, org=p.org_a, thread=t_answered,
                             folder="sent", subject="Re: Urgent: leave request",
                             at=now - timedelta(days=1))
        _status(c, box=box, org=p.org_a, thread=t_answered, status="AWAITING",
                last=ids["reply"])
        ids["open"] = _mail(c, box=box, org=p.org_a, thread=t_open, folder="inbox",
                            subject="Invoice due ASAP", at=now - timedelta(hours=5))
        _status(c, box=box, org=p.org_a, thread=t_open, status="NEEDS_REPLY",
                last=ids["open"])
        # AWAITING with the newest message inbound and no reply at all.
        ids["mislabelled"] = _mail(c, box=box, org=p.org_a, thread=t_mislabelled,
                                   folder="inbox", subject="Deadline for the audit",
                                   at=now - timedelta(hours=3))
        _status(c, box=box, org=p.org_a, thread=t_mislabelled, status="AWAITING",
                last=ids["mislabelled"])
        # Task 6176: an old keyword mail, and a recent one from a newsletter.
        ids["old"] = _mail(c, box=box, org=p.org_a, thread=f"old-{TAG}",
                           folder="inbox", subject="Old deadline notice",
                           at=now - timedelta(days=400))
        ids["bulk"] = _mail(c, box=box, org=p.org_a, thread=f"bulk-{TAG}",
                            folder="inbox", subject="Newsletter: last chance ASAP",
                            at=now - timedelta(hours=2))
        c.execute(text(
            "UPDATE email_messages SET from_address = CAST(:f AS jsonb) "
            "WHERE id = CAST(:i AS uuid)"),
            {"f": json.dumps({"name": "News", "email": f"news-{TAG}@bulk.test"}),
             "i": ids["bulk"]})
        c.execute(text(
            "INSERT INTO email_senders (account_id, email, name, category, "
            "organization_id) VALUES (CAST(:a AS uuid), :e, 'News', 'Newsletter', "
            "CAST(:o AS uuid))"),
            {"a": box, "e": f"news-{TAG}@bulk.test", "o": p.org_a})
        # Another member's mailbox reports the same thread id, as DONE.
        ids["theirs"] = _mail(c, box=other, org=p.org_a, thread=t_open, folder="inbox",
                              subject="Their copy", at=now - timedelta(hours=4))
        _status(c, box=other, org=p.org_a, thread=t_open, status="DONE",
                last=ids["theirs"])
    try:
        yield SimpleNamespace(p=p, box=box, ids=ids)
    finally:
        with p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM email_thread_status WHERE account_id = "
                           "ANY(CAST(:b AS uuid[]))"), {"b": [box, other]})
            c.execute(text("DELETE FROM email_senders WHERE account_id = "
                           "ANY(CAST(:b AS uuid[]))"), {"b": [box, other]})
            c.execute(text("DELETE FROM email_messages WHERE id = ANY(CAST(:i AS uuid[]))"),
                      {"i": list(ids.values())})
            c.execute(text("DELETE FROM email_accounts WHERE user_id = ANY(:u)"),
                      {"u": [ME, OTHER]})


async def _list(w: Any, **kw: Any) -> dict[str, dict[str, Any]]:
    from gateway.routes.email.transport import messages

    async with _as_member(w.p, w.p.org_a):
        got = await _direct(messages.list_messages, account_id=w.box, folder="INBOX",
                            query=_QUERY, user=_user(ME, w.p.org_a), **kw)
    return {str(e["id"]): e for e in got["emails"]}


@pytest.mark.asyncio
async def test_r8_unanswered_leaves_out_the_mail_that_the_member_answered(world) -> None:
    w = world
    rows = await _list(w, unanswered=True)
    assert set(rows) == {w.ids["open"], w.ids["mislabelled"], w.ids["old"],
                         w.ids["bulk"]}, rows.keys()


@pytest.mark.asyncio
async def test_r8_each_row_carries_the_thread_state(world) -> None:
    w = world
    rows = await _list(w)
    assert set(rows) == {w.ids["answered"], w.ids["open"], w.ids["mislabelled"],
                         w.ids["old"], w.ids["bulk"]}
    assert rows[w.ids["answered"]]["reply_status"] == "AWAITING"
    assert rows[w.ids["answered"]]["answered_later"] is True
    # The status of this mailbox, never the DONE of the other mailbox.
    assert rows[w.ids["open"]]["reply_status"] == "NEEDS_REPLY"
    assert rows[w.ids["open"]]["answered_later"] is False
    assert rows[w.ids["mislabelled"]]["reply_status"] == "AWAITING"
    assert rows[w.ids["mislabelled"]]["answered_later"] is False


@pytest.mark.asyncio
async def test_r8_the_count_agrees_with_the_filter(world) -> None:
    from gateway.routes.email.transport import messages

    w = world
    async with _as_member(w.p, w.p.org_a):
        got = await _direct(messages.list_messages, account_id=w.box, folder="INBOX",
                            query=_QUERY, unanswered=True, collapse=True,
                            user=_user(ME, w.p.org_a))
    assert got["total"] == 4


@pytest.mark.asyncio
async def test_r8_find_priority_urgent_omits_the_answered_mail(world, monkeypatch) -> None:
    """The chat tool over the real route: the leave request is gone, and the
    open invoice says "needs reply"."""
    from gateway.routes.email.transport import messages

    w = world
    spec = importlib.util.spec_from_file_location("ea_emr1_r8", _AGENT)
    assert spec and spec.loader
    agents = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(agents)

    async def _get(path: str, params: dict[str, Any] | None = None) -> Any:
        assert path == "/email/messages", path
        kw = dict(params or {})
        kw["page"], kw["page_size"] = int(kw["page"]), int(kw["page_size"])
        for flag in ("unanswered", "exclude_bulk"):
            if flag in kw:
                kw[flag] = kw[flag] == "true"
        async with _as_member(w.p, w.p.org_a):
            return await _direct(messages.list_messages, user=_user(ME, w.p.org_a), **kw)

    monkeypatch.setattr(agents, "_get", _get)
    out = await agents.find_priority(account_id=w.box, kind="urgent")
    assert "leave request" not in out, out
    assert "Invoice due ASAP" in out and "[needs reply]" in out, out
    audit = next(line for line in out.splitlines() if "Deadline for the audit" in line)
    assert "awaiting" not in audit, audit


@pytest.mark.asyncio
async def test_r8_urgent_window_and_bulk_senders(world, monkeypatch) -> None:
    """Task 6176: the route takes the window (received_after) and leaves out
    bulk senders (exclude_bulk). The old mail and the newsletter drop out."""
    w = world
    since = (datetime.now(UTC) - timedelta(days=14)).isoformat()
    rows = await _list(w, unanswered=True, exclude_bulk=True, received_after=since)
    assert set(rows) == {w.ids["open"], w.ids["mislabelled"]}, rows.keys()
    # Each filter alone cuts one mail only.
    assert w.ids["bulk"] not in await _list(w, exclude_bulk=True)
    assert w.ids["old"] not in await _list(w, received_after=since)
