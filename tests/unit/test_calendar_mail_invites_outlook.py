"""WS-CAL CE-16c — an Outlook invite reaches the calendar (R8).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 · task 4992.

The R8 tests run the REAL sync cycle, the REAL Graph parse and read, the
registered hook and the REAL writer, on a promoted scratch database as the app
role. The Graph replies are recorded and answered by a mock transport. No test
calls Microsoft. ⚠️ No real Graph invite is recorded yet, so one must be
checked before any flip of the flag.

The off flag, the retry, the shared mailbox and the spam folder are the shared
step of CE-16b: ``tests/unit/test_calendar_mail_invites_gmail.py``.

**The mutations (R7).** Each turns the named test red.

* M1. ``outlook.py``: drop ``has_invite_part`` from the parse.
  ``test_r8_an_outlook_invite_makes_one_entry_with_the_uid_of_the_meeting``.
* M2. ``outlook.py``: add ``eventMessageResponse`` to ``_INVITE_TYPES``.
  ``test_only_a_meeting_mail_is_marked``.
* M3. ``outlook.py``: drop the ``INVITE_MIME_MAX`` stop.
  ``test_the_read_takes_one_request_and_bounds_the_size``.
* M5. ``outlook.py``: answer None for a 404.
  ``test_the_read_takes_one_request_and_bounds_the_size``.
* M4. ``outlook.py``: drop the ``message`` branch of the walk.
  ``test_the_calendar_part_is_found_and_an_attached_mail_stays_closed``.
"""
# ruff: noqa: F811 - pytest takes the imported fixtures by name.
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage as Mime
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from acb_common.ical import norm_uid
from acb_common.invite import SIZE_MAX
from email_ingestion import post_sync
from email_ingestion import scheduler as sched
from email_ingestion.providers.base import ProviderRateLimited, SyncResult
from email_ingestion.providers.outlook import (
    INVITE_MIME_MAX,
    OutlookProvider,
    _calendar_text,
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

REQUEST = "#microsoft.graph.eventMessageRequest"
#: The GlobalObjectId of an Exchange meeting. Graph gives it as ``iCalUId``,
#: and the MIME of the invite gives it as ``UID``.
GOID = ("040000008200E00074C5B7101A82E00800000000" "B0A1B2C3D4E5F601"
        "000000000000000010000000" "0123456789ABCDEF0123456789ABCDEF")


def invite(*, uid: str = GOID, **kw: Any) -> str:
    start = (datetime.now(UTC) + timedelta(days=7)).replace(microsecond=0)
    return ics(uid=uid, start=f"DTSTART:{start:%Y%m%dT%H%M%SZ}",
               end=f"DTEND:{start + timedelta(hours=1):%Y%m%dT%H%M%SZ}", **kw)


def mime(data: str | None, *, attached_mail: bool = False,
         as_file: bool = False, filler: int = 0) -> bytes:
    """The raw mail that ``/$value`` answers."""
    msg = Mime()
    msg["From"] = f"Host <{HOST}>"
    msg["To"] = ANA
    msg["Subject"] = "Review"
    msg.set_content("see invite")
    if data is not None:
        if attached_mail:
            inner = Mime()
            inner.set_content("old")
            inner.add_attachment(data.encode(), maintype="text", subtype="calendar")
            msg.add_attachment(inner)
        elif as_file:
            msg.add_attachment(data.encode(), maintype="application",
                               subtype="octet-stream", filename="Invite.ICS")
        else:
            msg.add_alternative(data, subtype="calendar")
    if filler:
        msg.add_attachment(b"x" * filler, maintype="application", subtype="pdf",
                           filename="deck.pdf")
    return msg.as_bytes()


def message(mid: str, kind: str | None = REQUEST) -> dict[str, Any]:
    """A recorded item of a message list."""
    item = {
        "id": mid, "conversationId": f"t-{mid}", "subject": "Review",
        "from": {"emailAddress": {"name": "Host", "address": HOST}},
        "toRecipients": [{"emailAddress": {"address": ANA}}],
        "receivedDateTime": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "bodyPreview": "see invite",
    }
    if kind:
        item["@odata.type"] = kind
    return item


class _Outlook(OutlookProvider):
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

    def listed(self, mid: str, kind: str | None = REQUEST) -> Any:
        parsed = self._parse_graph_message(message(mid, kind))
        parsed.folder = "inbox"
        return parsed

    async def sync_messages(self, **_kw: Any) -> SyncResult:
        return SyncResult(messages=[self.listed(i) for i in self.sweep],
                          new_history_id="200")

    async def _get_client(self) -> httpx.AsyncClient:
        def answer(request: httpx.Request) -> httpx.Response:
            key = request.url.path.split("/me/messages/")[-1]
            self.requests.append(key)
            reply = self.replies.get(key.removesuffix("/$value"))
            if reply is None:
                return httpx.Response(404, json={})
            if isinstance(reply, int):
                return httpx.Response(reply, json={})
            return httpx.Response(200, content=reply)

        return httpx.AsyncClient(
            transport=httpx.MockTransport(answer),
            base_url="https://graph.microsoft.com/v1.0")


# ── Unit: the mark, the part and the read ──────────────────────────────────


def test_only_a_meeting_mail_is_marked() -> None:
    box = _Outlook({})
    assert box.listed("m1").has_invite_part is True
    assert box.listed("m2", "#microsoft.graph.eventMessage").has_invite_part is True
    assert box.listed("m3", "#microsoft.graph.eventMessageResponse").has_invite_part is False
    assert box.listed("m4", None).has_invite_part is False


def test_the_calendar_part_is_found_and_an_attached_mail_stays_closed() -> None:
    data = invite()
    for raw in (mime(data), mime(data, as_file=True)):
        found = _calendar_text(raw)
        assert found is not None and f"UID:{GOID}" in found
    assert _calendar_text(mime(data, attached_mail=True)) is None
    assert _calendar_text(mime(None)) is None
    assert _calendar_text(mime("A" * (SIZE_MAX + 1), as_file=True)) is None
    assert _calendar_text(b"\x00\xff not a mail") is None
    unknown = (b"Content-Type: text/calendar; charset=x-no-such\r\n\r\nBEGIN:VCALENDAR")
    assert _calendar_text(unknown) == "BEGIN:VCALENDAR"


@pytest.mark.asyncio
async def test_the_read_takes_one_request_and_bounds_the_size() -> None:
    box = _Outlook({
        "m1": mime(invite()), "plain": mime(None),
        "big": mime(invite(), filler=INVITE_MIME_MAX),
        "down": 500, "slow": 429,
    })
    assert f"UID:{GOID}" in (await box.get_calendar_text("m1") or "")
    assert box.requests == ["m1/$value"]
    for empty in ("plain", "big"):
        assert await box.get_calendar_text(empty) is None
    # "moved": a 404 raises, so the mark stays for the new id of the mail.
    for failed in ("down", "moved"):
        with pytest.raises(httpx.HTTPStatusError):
            await box.get_calendar_text(failed)
    with pytest.raises(ProviderRateLimited):
        await box.get_calendar_text("slow")


# ── R8: the real cycle ─────────────────────────────────────────────────────


@pytest.fixture
def outlook(mail, monkeypatch):
    import acb_llm.key_store as key_store_mod

    box = _Outlook({})
    monkeypatch.setattr(key_store_mod, "get_key_store", lambda: SimpleNamespace(
        decrypt=lambda blob: json.dumps({"refresh_token": "r"}), encrypt=lambda v: "x"))
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: box)
    for name, fn in (("invites_wanted", invites_allowed),
                     ("apply_mail_invite", apply_mail_invite)):
        monkeypatch.setattr(post_sync.hooks, name, fn)
    with mail.p.admin_engine.begin() as c:
        c.execute(text("UPDATE email_accounts SET provider = 'outlook', "
                       "initial_sync_done = true, last_history_id = '100' "
                       "WHERE id = ANY(CAST(:i AS uuid[]))"),
                  {"i": list(mail.boxes.values())})
    mail.outlook = box
    return mail


async def _cycle(w: Any, *sweep: str) -> dict[str, Any]:
    w.outlook.sweep = list(sweep)
    async with tenant_engine_scope(_dsn(w.p)):
        return await sched._sync_cycle(w.boxes["ana"], organization_id=w.org)


def _rows(w: Any, sql: str, **params: Any) -> list[Any]:
    with w.p.admin_engine.connect() as c:
        return list(c.execute(text(sql), params).fetchall())


def _entries(w: Any) -> list[Any]:
    return _rows(w, "SELECT kind, status, ical_uid, mail_message_id, invite_list "
                    "FROM calendar_entries WHERE owner_email = :e", e=ANA)


def _marks(w: Any) -> dict[str, int | None]:
    return {r.provider_message_id: r.invite_tries for r in _rows(
        w, "SELECT provider_message_id, invite_tries FROM email_messages "
           "WHERE account_id = ANY(CAST(:i AS uuid[]))", i=list(w.boxes.values()))}


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_mail_that_moved_before_its_read_keeps_its_mark(outlook) -> None:
    outlook.outlook.replies = {}  # Graph answers 404 for the old id
    assert "error" not in await _cycle(outlook, "m1")
    assert _marks(outlook) == {"m1": 1} and _entries(outlook) == []


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_an_outlook_invite_makes_one_entry_with_the_uid_of_the_meeting(outlook) -> None:
    outlook.outlook.replies = {"m1": mime(invite())}
    assert "error" not in await _cycle(outlook, "m1")
    (row,) = _entries(outlook)
    assert (row.kind, row.status, row.invite_list) == ("invite", "confirmed", "grid")
    # The synced copy of the meeting holds the same value from ``iCalUId``.
    assert row.ical_uid == norm_uid(GOID) and row.mail_message_id is not None
    assert _marks(outlook) == {"m1": None}
    outlook.outlook.requests.clear()
    await _cycle(outlook, "m1")  # a replay of the same mail
    # The body backfill of the sync reads the mail. The invite read does not.
    assert "m1/$value" not in outlook.outlook.requests and len(_entries(outlook)) == 1
