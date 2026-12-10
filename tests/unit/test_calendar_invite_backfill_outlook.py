"""WS-CAL CE-16h2 — the one-time Outlook read of the invites that came while
the flag was off (R8).

Task 5807. Graph keeps the calendar data of an Outlook meeting mail out of the
attachments, so the ``.ics`` read of CE-16h (5781) marks no Outlook mail. The
step lists the meeting mail through Graph one time, and marks the stored rows.

The R8 tests run the REAL sync cycle, the REAL Graph list, parse and read, the
registered hook and the REAL writer, on a promoted scratch database as the app
role. Graph is a mock transport. No test calls Microsoft.

**The mutations (R7).** Each turns the named test red.

* M1. ``mail_invites.py``: drop the ``_graph_backfill`` call.
  ``test_r8_an_old_outlook_meeting_mail_with_no_ics_row_makes_one_entry``.
* M2. ``mail_invites.py``: drop ``_GRAPH_DONE``.
  ``test_r8_an_old_outlook_meeting_mail_with_no_ics_row_makes_one_entry``.
* M3. ``mail_invites.py``: drop the ``SENT`` rule from ``_GRAPH_MARK``.
  ``test_r8_an_old_outlook_meeting_mail_with_no_ics_row_makes_one_entry``.
* M4. ``mail_invites.py``: write the record after a rate limit.
  ``test_r8_a_rate_limit_or_a_5xx_lists_again_and_a_403_does_not``.
* M5. ``mail_invites.py``: drop ``a.shared_since IS NULL`` from ``_BOX``.
  ``test_r8_a_shared_mailbox_and_a_new_mailbox_send_no_list``.
* M6. ``outlook.py``: drop the ``_INVITE_TYPES`` check of the list.
  ``test_the_list_takes_only_meeting_mail_and_follows_only_graph_links``.
* M7. ``outlook.py``: drop ``_graph_link`` on the next link.
  ``test_the_list_takes_only_meeting_mail_and_follows_only_graph_links``.
* M8. ``mail_invites.py``: count any failure with a status as final.
  ``test_r8_a_refused_token_refresh_lists_again_until_the_retry_time``.
* M9. ``mail_invites.py``: drop the ``GRAPH_RETRY_UNTIL`` bound.
  ``test_r8_a_refused_token_refresh_lists_again_until_the_retry_time``.
"""
# ruff: noqa: F811 - pytest takes the imported fixtures by name.
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from email_ingestion import mail_invites
from email_ingestion import scheduler as sched
from email_ingestion.providers.base import ProviderRateLimited
from email_ingestion.providers.gmail import GmailProvider
from sqlalchemy import text

from tests.unit import test_calendar_mail_invites_outlook as o
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_calendar_mail_invites import HOST, mail  # noqa: F401
from tests.unit.test_calendar_mail_invites_outlook import outlook  # noqa: F401
from tests.unit.test_calendar_sync_read import _dsn, world  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_INFRA = Path(__file__).resolve().parents[2] / "infra" / "postgres"
_BASE = "https://graph.microsoft.com/v1.0"
EVENT = "#microsoft.graph.eventMessage"


class _Box(o._Outlook):
    """``_Outlook`` with a recorded ``/me/messages`` list of pages."""

    def __init__(self) -> None:
        super().__init__({})
        self.pages: list[list[dict[str, Any]]] = [[]]
        self.list_status: int | None = None
        self.next_link: str | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        def answer(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/me/messages"):
                self.requests.append("LIST")
                if self.list_status is not None:
                    return httpx.Response(self.list_status, json={})
                n = int(request.url.params.get("page", "0"))
                body: dict[str, Any] = {"value": self.pages[n]}
                if n + 1 < len(self.pages):
                    body["@odata.nextLink"] = (
                        self.next_link or f"{_BASE}/me/messages?page={n + 1}")
                return httpx.Response(200, json=body)
            key = path.split("/me/messages/")[-1]
            self.requests.append(key)
            reply = self.replies.get(key.removesuffix("/$value"))
            if reply is None:
                return httpx.Response(404, json={})
            return httpx.Response(200, content=reply)

        return httpx.AsyncClient(transport=httpx.MockTransport(answer), base_url=_BASE)


def _item(mid: str, kind: str | None = o.REQUEST) -> dict[str, Any]:
    item: dict[str, Any] = {"id": mid}
    if kind:
        item["@odata.type"] = kind
    return item


# ── Unit ───────────────────────────────────────────────────────────────────


def test_the_migration_is_expand_only() -> None:
    sql = next(p.read_text(encoding="utf-8") for p in _INFRA.glob("*.sql")
               if "invite_graph_backfill_at" in p.read_text(encoding="utf-8"))
    body = sql.split("BEGIN;")[1]
    assert "ADD COLUMN IF NOT EXISTS invite_graph_backfill_at TIMESTAMPTZ NULL" in body
    assert "lock_timeout" in body and "DEFAULT" not in body and "UPDATE" not in body


def test_gmail_has_no_list_so_its_mail_is_never_read_twice() -> None:
    assert not hasattr(GmailProvider, "list_invite_ids")


@pytest.mark.asyncio
async def test_the_list_takes_only_meeting_mail_and_follows_only_graph_links() -> None:
    box = _Box()
    box.pages = [[_item("r1"), _item("plain", None), _item("c1", EVENT)],
                 [_item("ans", "#microsoft.graph.eventMessageResponse"), _item("r2")]]
    now = datetime.now(UTC)
    assert await box.list_invite_ids(since=now - timedelta(days=60), until=now) == [
        "r1", "c1", "r2"]
    assert box.requests == ["LIST", "LIST"]
    box.next_link = "https://evil.test/me/messages?page=1"
    box.requests.clear()
    with pytest.raises(RuntimeError, match="not a Graph link"):
        await box.list_invite_ids(since=now - timedelta(days=60), until=now)
    assert box.requests == ["LIST"]
    box.list_status = 429
    with pytest.raises(ProviderRateLimited):
        await box.list_invite_ids(since=now - timedelta(days=60), until=now)


# ── R8: the real cycle ─────────────────────────────────────────────────────


@pytest.fixture
def box(outlook, monkeypatch):
    b = _Box()
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: b)
    outlook.outlook = b
    from acb_common import get_settings
    monkeypatch.setattr(get_settings(), "calendar_invites_orgs", "*", raising=False)
    monkeypatch.setattr(mail_invites, "BACKFILL_BEFORE",
                        datetime.now(UTC) - timedelta(hours=1))
    # A failing list retries in each test, whatever the date of the run.
    monkeypatch.setattr(mail_invites, "GRAPH_RETRY_UNTIL",
                        datetime.now(UTC) + timedelta(days=1))
    with outlook.p.admin_engine.begin() as c:
        c.execute(text("UPDATE email_accounts SET created_at = now() - interval '200 days', "
                       "invite_backfill_at = now() - interval '1 hour' "
                       "WHERE id = ANY(CAST(:i AS uuid[]))"),
                  {"i": list(outlook.boxes.values())})
    return outlook


def _store(w: Any, pid: str, *, folder: str = "inbox", age: str = "2 days",
           box: str = "ana") -> None:
    """A mail that the sync stored while the flag was off: no mark, no file."""
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, folder, "
            "from_address, to_addresses, received_at, organization_id) VALUES ("
            "CAST(:a AS uuid), :p, :f, jsonb_build_object('email', CAST(:h AS text)), "
            "'[]'::jsonb, now() - CAST(:age AS interval), CAST(:o AS uuid))"),
            {"a": w.boxes[box], "p": pid, "f": folder, "h": HOST, "age": age,
             "o": w.org})


def _stamp(w: Any, box: str = "ana") -> Any:
    (row,) = o._rows(w, "SELECT invite_graph_backfill_at FROM email_accounts "
                        "WHERE id = CAST(:i AS uuid)", i=w.boxes[box])
    return row.invite_graph_backfill_at


def _past_invite() -> str:
    start = (datetime.now(UTC) - timedelta(days=5)).replace(microsecond=0)
    return o.ics(uid="past@x.test", start=f"DTSTART:{start:%Y%m%dT%H%M%SZ}",
                 end=f"DTEND:{start + timedelta(hours=1):%Y%m%dT%H%M%SZ}")


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_an_old_outlook_meeting_mail_with_no_ics_row_makes_one_entry(box) -> None:
    w = box
    for pid, folder, age in (("req", "inbox", "2 days"), ("past", "inbox", "6 days"),
                             ("sent", "sent", "2 days"), ("old", "inbox", "90 days"),
                             ("plain", "inbox", "2 days"), ("junk", "junk", "2 days")):
        _store(w, pid, folder=folder, age=age)
    w.outlook.pages = [[_item("req"), _item("past", EVENT), _item("sent"),
                        _item("old"), _item("junk"), _item("plain", None),
                        _item("gone")]]
    w.outlook.replies = {"req": o.mime(o.invite()), "past": o.mime(_past_invite())}
    assert "error" not in await o._cycle(w)
    (row,) = o._entries(w)
    assert (row.kind, row.status, row.invite_list) == ("invite", "confirmed", "grid")
    assert w.outlook.requests[0] == "LIST"
    assert sorted(r for r in w.outlook.requests if r.endswith("$value")) == [
        "past/$value", "req/$value"]
    # A Sent copy, mail past the 60 days, junk and plain mail are not marked.
    assert o._marks(w) == {"req": None, "past": None, "sent": None, "old": None,
                           "plain": None, "junk": None}
    first = _stamp(w)
    assert first is not None
    w.outlook.requests.clear()
    assert "error" not in await o._cycle(w)
    # The body read of the sync asks for each mail. The list and the invite
    # read do not run again.
    assert not [r for r in w.outlook.requests if r == "LIST" or r.endswith("$value")]
    assert _stamp(w) == first and len(o._entries(w)) == 1


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_rate_limit_or_a_5xx_lists_again_and_a_403_does_not(box) -> None:
    w = box
    _store(w, "req")
    w.outlook.pages = [[_item("req")]]
    w.outlook.replies = {"req": o.mime(o.invite())}
    for status in (429, 503):
        w.outlook.list_status = status
        w.outlook.requests.clear()
        assert "error" not in await o._cycle(w)
        assert w.outlook.requests.count("LIST") == 1 and _stamp(w) is None
        assert o._marks(w) == {"req": None}
    w.outlook.list_status = 403
    await o._cycle(w)
    assert _stamp(w) is not None and o._marks(w) == {"req": None}
    w.outlook.requests.clear()
    await o._cycle(w)
    assert "LIST" not in w.outlook.requests and o._entries(w) == []


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_the_list_marks_nothing_that_already_waits(box) -> None:
    w = box
    _store(w, "req")
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE email_messages SET invite_tries = 7 "
                       "WHERE provider_message_id = 'req'"))
    w.outlook.pages = [[_item("req")]]
    async with tenant_engine_scope(_dsn(w.p)):
        await mail_invites._graph_backfill(w.org, w.boxes["ana"], w.outlook.list_invite_ids)
    assert o._marks(w) == {"req": 7} and _stamp(w) is not None


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_shared_mailbox_and_a_new_mailbox_send_no_list(box) -> None:
    w = box
    _store(w, "s1", box="team")
    w.outlook.pages = [[_item("s1")]]
    async with tenant_engine_scope(_dsn(w.p)):
        await mail_invites.run_pending_invites(w.org, w.boxes["team"], w.outlook)
    assert w.outlook.requests == [] and o._marks(w) == {"s1": None}
    assert _stamp(w, "team") is None
    # A mailbox made after the flip: its first import marks its mail.
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE email_accounts SET created_at = now() "
                       "WHERE id = CAST(:i AS uuid)"), {"i": w.boxes["ana"]})
    assert "error" not in await o._cycle(w)
    assert "LIST" not in w.outlook.requests and _stamp(w) is None


def test_the_log_holds_no_id_list() -> None:
    src = Path(mail_invites.__file__).read_text(encoding="utf-8")
    assert "listed=%d" in src and "ids=%" not in src


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_refused_token_refresh_lists_again_until_the_retry_time(
    box, monkeypatch,
) -> None:
    """Review P2: a 400 of the token endpoint is not a refusal of the list."""
    w = box
    _store(w, "req")
    token = httpx.Request("POST", "https://login.microsoftonline.com/x/token")
    calls: list[int] = []

    async def refused(**_kw: Any) -> list[str]:
        calls.append(1)
        raise httpx.HTTPStatusError(
            "invalid_grant", request=token,
            response=httpx.Response(400, request=token))

    monkeypatch.setattr(w.outlook, "list_invite_ids", refused)
    # The clock of the test never reaches the bound (review round 2 P1).
    monkeypatch.setattr(mail_invites, "GRAPH_RETRY_UNTIL",
                        datetime.now(UTC) + timedelta(days=1))
    async with tenant_engine_scope(_dsn(w.p)):
        for _ in range(2):
            await mail_invites.run_pending_invites(w.org, w.boxes["ana"], w.outlook)
    assert len(calls) == 2 and _stamp(w) is None
    monkeypatch.setattr(mail_invites, "GRAPH_RETRY_UNTIL",
                        datetime.now(UTC) - timedelta(seconds=1))
    async with tenant_engine_scope(_dsn(w.p)):
        await mail_invites.run_pending_invites(w.org, w.boxes["ana"], w.outlook)
    assert len(calls) == 3 and _stamp(w) is not None and o._marks(w) == {"req": None}
