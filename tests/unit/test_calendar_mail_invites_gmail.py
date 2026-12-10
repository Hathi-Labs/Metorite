"""WS-CAL CE-16b — a Gmail invite reaches the calendar (R8).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 · task 4991.

The R8 tests run the REAL sync cycle, the REAL Gmail parse and read, the
registered hook and the REAL writer, on a promoted scratch database as the app
role. The Gmail replies are recorded and answered by a mock transport. No test
calls Google.

**The mutations (R7).** Each turns the named test red.

* M1. ``persist.py``: drop ``mark_invite and``.
  ``test_r8_with_the_flag_off_nothing_is_marked_or_read``.
* M2. ``mail_invites.py``: clear the mark before the writer commits, in its own
  session. ``test_r8_a_failed_write_is_read_again_after_the_cursor_moved``.
* M3. ``mail_invites.py``: drop ``a.shared_since IS NULL``.
  ``test_r8_a_shared_mailbox_costs_no_read``.
* M4. ``invites.py``: drop ``_is_over``.
  ``test_r8_an_old_mail_makes_no_row_for_a_meeting_that_is_over``.
"""
# ruff: noqa: F811 - pytest takes the imported fixtures by name.
from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from acb_common.db import bind_tenant, release_tenant
from acb_common.invite import SIZE_MAX
from email_ingestion import mail_invites, post_sync
from email_ingestion import scheduler as sched
from email_ingestion.providers.base import ProviderRateLimited, SyncResult
from email_ingestion.providers.gmail import (
    GmailProvider,
    GmailRateLimited,
    _gmail_calendar_part,
)
from gateway.calendar_sync.flags import invites_allowed
from gateway.calendar_sync.invites import apply_mail_invite
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_calendar_mail_invites import HOST, ics, mail  # noqa: F401
from tests.unit.test_calendar_sync_read import ANA, _dsn, world  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_INFRA = Path(__file__).resolve().parents[2] / "infra" / "postgres"


def _b64(value: str) -> str:
    return base64.urlsafe_b64encode(value.encode()).decode().rstrip("=")


def _when(days: int) -> tuple[str, str]:
    start = (datetime.now(UTC) + timedelta(days=days)).replace(microsecond=0)
    return (f"DTSTART:{start:%Y%m%dT%H%M%SZ}",
            f"DTEND:{start + timedelta(hours=1):%Y%m%dT%H%M%SZ}")


def invite(*, days: int = 7, **kw: Any) -> str:
    start, end = _when(days)
    return ics(start=start, end=end, **kw)


def message(mid: str, calendar: dict | None, *, labels: tuple[str, ...] = ("INBOX",)) -> dict:
    """A recorded ``format=full`` reply."""
    parts = [{"mimeType": "text/plain", "body": {"data": _b64("see invite"), "size": 10}}]
    if calendar is not None:
        parts.append(calendar)
    return {
        "id": mid, "threadId": f"t-{mid}", "labelIds": list(labels), "snippet": "see",
        "internalDate": str(int(datetime.now(UTC).timestamp() * 1000)),
        "payload": {"mimeType": "multipart/mixed", "parts": parts, "headers": [
            {"name": "From", "value": f"Host <{HOST}>"},
            {"name": "To", "value": ANA},
            {"name": "Subject", "value": "Review"}]},
    }


def inline(data: str) -> dict:
    return {"mimeType": "text/calendar",
            "body": {"data": _b64(data), "size": len(data)}}


def attached(att: str, size: int) -> dict:
    return {"mimeType": "application/octet-stream", "filename": "Invite.ICS",
            "body": {"attachmentId": att, "size": size}}


class _Gmail(GmailProvider):
    """The real parse and the real calendar read, over recorded replies. The
    listing is stubbed, so a test says which mail one sweep returns."""

    def __init__(self, replies: dict[str, Any]) -> None:
        super().__init__({"access_token": "t", "refresh_token": "r"})
        self.replies = replies
        self.sweep: list[str] = []
        self.requests: list[str] = []

    async def authenticate(self) -> bool:
        return True

    def credentials_dirty(self) -> bool:
        return False

    def export_credentials(self) -> dict[str, Any]:
        return {"refresh_token": "r"}

    async def sync_messages(self, **_kw: Any) -> SyncResult:
        return SyncResult(
            messages=[self._parse_gmail_message(self.replies[i]) for i in self.sweep],
            new_history_id="200")

    async def _get_client(self) -> httpx.AsyncClient:
        def answer(request: httpx.Request) -> httpx.Response:
            key = request.url.path.split("/users/me/messages/")[-1]
            self.requests.append(key)
            reply = self.replies.get(key)
            if reply is None:
                return httpx.Response(404, json={})
            if reply == 429:  # the guard of the real client raises this class
                raise GmailRateLimited(httpx.Response(429, request=request), tries=1)
            if isinstance(reply, int):
                return httpx.Response(reply, json={})
            return httpx.Response(200, json=reply)

        return httpx.AsyncClient(
            transport=httpx.MockTransport(answer),
            base_url="https://gmail.googleapis.com/gmail/v1")


# ── Unit: the part and the read ────────────────────────────────────────────


def test_the_calendar_part_is_found_and_an_attached_mail_stays_closed() -> None:
    text_cal = inline(invite())
    file = attached("a1", 10)
    assert _gmail_calendar_part({"parts": [file, text_cal]}) is text_cal
    assert _gmail_calendar_part({"parts": [{"parts": [file]}]}) is file
    assert _gmail_calendar_part(
        {"parts": [{"mimeType": "message/rfc822", "parts": [text_cal]}]}) is None
    assert _gmail_calendar_part({"parts": [{"mimeType": "text/calendar", "body": {}}]}) is None
    parsed = _Gmail({})._parse_gmail_message(message("m1", text_cal))
    assert parsed.has_invite_part is True and parsed.body_text == "see invite"
    assert _Gmail({})._parse_gmail_message(message("m2", None)).has_invite_part is False


@pytest.mark.asyncio
async def test_the_read_takes_two_requests_at_most_and_bounds_the_size() -> None:
    data = invite()
    box = _Gmail({
        "m1": message("m1", attached("a1", len(data))),
        "m1/attachments/a1": {"data": _b64(data)},
        "big": message("big", attached("a2", SIZE_MAX + 1)),
        "lie": message("lie", attached("a3", 1)),
        "lie/attachments/a3": {"data": "A" * (SIZE_MAX * 2)},
        "plain": message("plain", None),
        "down": 500,
        "slow": 429,
    })
    assert await box.get_calendar_text("m1") == data
    assert box.requests == ["m1", "m1/attachments/a1"]
    box.requests.clear()
    assert await box.get_calendar_text("big") is None
    assert box.requests == ["big"]
    for gone in ("lie", "plain", "missing"):
        assert await box.get_calendar_text(gone) is None
    with pytest.raises(httpx.HTTPStatusError):
        await box.get_calendar_text("down")
    with pytest.raises(ProviderRateLimited):
        await box.get_calendar_text("slow")


# ── R8: the real cycle ─────────────────────────────────────────────────────


@pytest.fixture
def gmail(mail, monkeypatch):
    import acb_llm.key_store as key_store_mod

    box = _Gmail({})
    monkeypatch.setattr(key_store_mod, "get_key_store", lambda: SimpleNamespace(
        decrypt=lambda blob: json.dumps({"refresh_token": "r"}), encrypt=lambda v: "x"))
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: box)
    for name, fn in (("invites_wanted", invites_allowed),
                     ("apply_mail_invite", apply_mail_invite)):
        monkeypatch.setattr(post_sync.hooks, name, fn)
    with mail.p.admin_engine.begin() as c:
        c.execute(text("UPDATE email_accounts SET initial_sync_done = true, "
                       "last_history_id = '100' WHERE id = ANY(CAST(:i AS uuid[]))"),
                  {"i": list(mail.boxes.values())})
    mail.gmail = box
    return mail


async def _cycle(w: Any, *sweep: str, box: str = "ana") -> dict[str, Any]:
    w.gmail.sweep = list(sweep)
    async with tenant_engine_scope(_dsn(w.p)):
        return await sched._sync_cycle(w.boxes[box], organization_id=w.org)


def _rows(w: Any, sql: str, **params: Any) -> list[Any]:
    with w.p.admin_engine.connect() as c:
        return list(c.execute(text(sql), params).fetchall())


def _entries(w: Any) -> list[Any]:
    return _rows(w, "SELECT owner_email, kind, status, mail_message_id, invite_list "
                    "FROM calendar_entries WHERE owner_email = :e", e=ANA)


def _marks(w: Any) -> dict[str, int | None]:
    return {r.provider_message_id: r.invite_tries for r in _rows(
        w, "SELECT provider_message_id, invite_tries FROM email_messages "
           "WHERE account_id = ANY(CAST(:i AS uuid[]))", i=list(w.boxes.values()))}


def test_the_migration_is_expand_only() -> None:
    # The file that adds the column, by name. Migration 661 names
    # invite_tries in a comment, so the first glob hit depended on the order
    # of the file system (release gate of 2026-12-09, task 5808).
    sql = (_INFRA / "609_email_invite_pending.sql").read_text(encoding="utf-8")
    assert "ADD COLUMN IF NOT EXISTS invite_tries SMALLINT NULL" in sql
    assert "lock_timeout" in sql and "DEFAULT" not in sql.split("BEGIN;")[1]


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_gmail_invite_makes_one_entry_and_a_replay_adds_none(gmail) -> None:
    data = invite()
    gmail.gmail.replies = {"m1": message("m1", inline(data)),
                           "m2": message("m2", attached("a1", len(data))),
                           "m2/attachments/a1": {"data": _b64(data)}}
    assert "error" not in await _cycle(gmail, "m1")
    (row,) = _entries(gmail)
    assert (row.kind, row.status, row.invite_list) == ("invite", "confirmed", "grid")
    assert row.mail_message_id is not None and _marks(gmail) == {"m1": None}
    gmail.gmail.requests.clear()
    await _cycle(gmail, "m1")  # a replay of the same mail
    assert gmail.gmail.requests == [] and len(_entries(gmail)) == 1
    await _cycle(gmail, "m2")  # the same invite as a file
    assert len(_entries(gmail)) == 1 and _marks(gmail) == {"m1": None, "m2": None}


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_failed_write_is_read_again_after_the_cursor_moved(gmail, monkeypatch) -> None:
    gmail.gmail.replies = {"m1": message("m1", inline(invite()))}

    async def broken(db: Any, org: str, account_id: str, data: str, **kw: Any) -> str:
        await apply_mail_invite(db, org, account_id, data, **kw)
        raise RuntimeError("the write fails late")

    monkeypatch.setattr(post_sync.hooks, "apply_mail_invite", broken)
    assert "error" not in await _cycle(gmail, "m1")
    assert _entries(gmail) == [] and _marks(gmail) == {"m1": 1}
    (box,) = _rows(gmail, "SELECT last_history_id AS h FROM email_accounts "
                          "WHERE id = CAST(:i AS uuid)", i=gmail.boxes["ana"])
    assert box.h == "200"
    monkeypatch.setattr(post_sync.hooks, "apply_mail_invite", apply_mail_invite)
    await _cycle(gmail)  # an idle cycle: the sweep returns nothing
    assert len(_entries(gmail)) == 1 and _marks(gmail) == {"m1": None}


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_with_the_flag_off_nothing_is_marked_or_read(gmail, monkeypatch) -> None:
    from acb_common import get_settings

    gmail.gmail.replies = {"m1": message("m1", inline(invite()))}
    for orgs in ("", gmail.other):
        monkeypatch.setattr(get_settings(), "calendar_invites_orgs", orgs, raising=False)
        await _cycle(gmail, "m1")
        assert gmail.gmail.requests == [] and _entries(gmail) == []
        assert _marks(gmail) == {"m1": None}


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_shared_mailbox_costs_no_read(gmail) -> None:
    gmail.gmail.replies = {"s1": message("s1", inline(invite(to="team@cal-sync.test")))}
    await _cycle(gmail, "s1", box="team")
    assert gmail.gmail.requests == [] and _entries(gmail) == []


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_mail_in_spam_waits_and_a_gone_or_empty_mail_is_cleared(gmail) -> None:
    gmail.gmail.replies = {
        "spam": message("spam", inline(invite()), labels=("SPAM",)),
        "bad": message("bad", inline("not a calendar")),
    }
    await _cycle(gmail, "spam", "bad")
    assert _marks(gmail) == {"spam": 0, "bad": None} and _entries(gmail) == []
    assert gmail.gmail.requests == ["bad"]
    gmail.gmail.replies["spam"]["labelIds"] = ["INBOX"]
    await _cycle(gmail, "spam")  # the member moved it out of spam
    assert _marks(gmail)["spam"] is None and len(_entries(gmail)) == 1


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_an_old_mail_makes_no_row_for_a_meeting_that_is_over(gmail) -> None:
    gmail.gmail.replies = {
        "old": message("old", inline(invite(days=-30, uid="old@x.test"))),
        "gone": message("gone", inline(invite(days=-30, uid="off@x.test", method="CANCEL"))),
        "new": message("new", inline(invite(uid="new@x.test"))),
    }
    await _cycle(gmail, "old", "gone", "new")
    shown = _rows(gmail, "SELECT ical_uid FROM calendar_entries WHERE owner_email = :e "
                         "AND status = 'confirmed'", e=ANA)
    assert [r.ical_uid for r in shown] == ["new@x.test"]
    # The old cancel keeps a memory whose strike is over, and no old request wins.
    (memory,) = _rows(gmail, "SELECT ical_uid FROM calendar_entries WHERE owner_email = :e "
                             "AND cancelled_at < now() - interval '24 hours'", e=ANA)
    assert memory.ical_uid == "off@x.test"
    gmail.gmail.replies["late"] = message("late", inline(invite(
        uid="off@x.test", extra="RRULE:FREQ=WEEKLY")))
    gmail.gmail.replies["off"] = message(
        "off", inline(invite(days=-30, uid="new@x.test", seq=2, method="CANCEL")))
    await _cycle(gmail, "late", "off")  # a cancel still strikes a stored row
    assert [r.status for r in _entries(gmail)] == ["cancelled", "cancelled"]


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_date_at_the_end_of_time_is_written(gmail) -> None:
    gmail.gmail.replies = {"far": message("far", inline(ics(
        start="DTSTART;VALUE=DATE:99991230", end="")))}
    await _cycle(gmail, "far")
    assert len(_entries(gmail)) == 1 and _marks(gmail) == {"far": None}


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_step_that_breaks_never_fails_the_sync(gmail, monkeypatch) -> None:
    gmail.gmail.replies = {"m1": message("m1", inline(invite()))}

    async def broken(*_a: Any) -> None:
        raise RuntimeError("the step breaks")

    monkeypatch.setattr(mail_invites, "run_pending_invites", broken)
    assert "error" not in await _cycle(gmail, "m1")
    assert _marks(gmail) == {"m1": 0}


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_the_first_import_and_load_older_mark_their_mail(gmail) -> None:
    from acb_common.db import tenant_session
    from gateway.routes.email.core import _upsert_message

    gmail.gmail.replies = {"i1": message("i1", inline(invite())),
                           "o1": message("o1", inline(invite(uid="older@x.test")))}
    imported = gmail.gmail._parse_gmail_message(gmail.gmail.replies["i1"])

    async def batches(**_kw: Any):
        yield [imported]

    gmail.gmail.import_batches = batches  # type: ignore[method-assign]

    async def seed() -> str:
        return "150"

    gmail.gmail.seed_history_id = seed  # type: ignore[method-assign]
    with gmail.p.admin_engine.begin() as c:
        c.execute(text("UPDATE email_accounts SET initial_sync_done = false, "
                       "last_history_id = NULL WHERE id = CAST(:i AS uuid)"),
                  {"i": gmail.boxes["ana"]})
    assert "error" not in await _cycle(gmail)
    assert _marks(gmail) == {"i1": None} and len(_entries(gmail)) == 1
    token = bind_tenant(gmail.org)
    try:
        async with tenant_engine_scope(_dsn(gmail.p)), tenant_session(gmail.org) as db:
            await _upsert_message(
                db, gmail.boxes["ana"],
                gmail.gmail._parse_gmail_message(gmail.gmail.replies["o1"]))
    finally:
        release_tenant(token)
    assert _marks(gmail)["o1"] == 0


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_rate_limit_counts_no_try(gmail) -> None:
    parsed = gmail.gmail._parse_gmail_message(message("m1", inline(invite())))

    async def sweep(**_kw: Any) -> SyncResult:
        return SyncResult(messages=[parsed], new_history_id="200")

    gmail.gmail.sync_messages = sweep  # type: ignore[method-assign]
    gmail.gmail.replies = {"m1": 429}
    await _cycle(gmail)
    assert _marks(gmail) == {"m1": 0} and _entries(gmail) == []
