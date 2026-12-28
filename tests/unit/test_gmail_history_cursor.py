"""WS-17 EM-G4b — the Gmail history cursor and its recovery.

Spec: ``project-docs/specs/email_app_master_plan.md`` §12.3.5.2, items 1 to 7
and 11, the audit rules E-B1 to E-B3, and the known limit EM-G4a-f2 of
§12.3.5.1.

* **The seed (item 1, E-B3).** With no cursor, ``users.getProfile`` gives the
  seed FIRST. The sweep then runs and returns the seed. Before an import,
  ``_sync_cycle`` reads the seed, so the sweep after the import reads each
  change made during the import.
* **Every page (item 2).** The history read follows ``nextPageToken`` to the
  last page. The new cursor is the ``historyId`` of the last answer.
* **The label events (item 3).** ``labelsAdded`` and ``labelsRemoved`` fetch
  the message in full, so an archive, a read mark and a user label made in
  Gmail reach the row.
* **A stale cursor (items 5 and 6, E-B1).** A 404 seeds again and sweeps all
  mail back to the catch-up watermark. A sweep that stops short returns no
  cursor, so the stale one stays. After ``CATCH_UP_MAX_MISSES`` short loop
  cycles the scheduler writes the fresh seed and logs
  ``email.gmail_history_gap_abandoned``.
* **A failed fetch (EM-G4a-f2).** A 5xx or a transport error keeps the old
  position for that cycle. After ``GMAIL_FETCH_HOLD_CYCLES`` cycles in a row
  for one message, the cursor passes it and records it. A 404 is a message
  that is gone, and it never holds the cursor.
* **A deleted draft (E-B2).** A ``[DELETED]`` marker deletes a row in
  ``drafts`` and moves any other row to TRASH.
* **The cursor moves at each page (EM-G4b-f1, §12.3.12.2).** Each page
  fetches its messages before the next page is read. A finished page that is
  not the last sets the position to the ``id`` of its last record. A rate
  limit after a finished page keeps the finished pages, sets
  ``rate_limited``, and backs the loop off. A held fetch holds the cursor at
  the end of the page before its page. Fix round 1: a full read ends at the
  larger of the last record id and the ``historyId`` of the FIRST answer,
  and a later page fetches again an id that an earlier page fetched.
* **The first sweep goes on after a rate limit (EM-G4b-f2, §12.3.12.8).**
  The sweep reads INBOX, SENT and DRAFT before the user labels. A rate limit
  after a finished label keeps the finished labels and sets ``rate_limited``.
  The cursor then holds the seed and the labels left, and the next cycle
  goes on from there. A rate limit before a finished label still fails.

These tests use ``httpx.MockTransport``, because an ``AsyncMock`` client skips
the auth flow of the client seam. The provider makes no ``authenticate``
request, so each request that the fake sees is a call of the sync.

**R8.** ``TestTheCursorOnARealDatabase`` drives ``_sync_account`` end to end
against the phase-4-promoted catalog of ``test_h3_rls_promotion_rehearsal``,
as the role ``acb_app_h3rls`` (NOSUPERUSER, NOBYPASSRLS).

Run::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_gmail_history_cursor.py -v -rs
"""
from __future__ import annotations

import base64
import json
import logging
import uuid
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import email_ingestion.body_backfill as body_backfill
import email_ingestion.providers.gmail as gmail_mod
import email_ingestion.scheduler as sched
import httpx
import pytest
from acb_common.db import clear_tenant, release_tenant
from acb_common.settings import get_settings

# Import it before the ``fake`` fixture swaps ``httpx.AsyncClient``:
# ``openai``, which it imports, subclasses that class at import.
from acb_llm import key_store
from email_ingestion.persist import upsert_message
from email_ingestion.providers.app_credentials import OAuthApp
from email_ingestion.providers.base import (
    Attachment,
    EmailMessage,
    SyncResult,
    canonical_folder,
)
from email_ingestion.providers.gmail import (
    GMAIL_FETCH_HOLD_CYCLES,
    GMAIL_RESET_SWEEP_NAME,
    GmailProvider,
    GmailRateLimited,
)
from email_ingestion.providers.imap import IMAPProvider
from email_ingestion.providers.outlook import OutlookProvider
from gateway.routes.email import core
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_scheduler_tenancy import (
    _assert_non_priv,
    _purge,
    _Store,
)

# ``promoted`` and ``app_engine`` are fixtures, used by name, so the import is
# load-bearing even though it reads as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

API = "/gmail/v1/users/me"
LOGGER = "email_ingestion.providers.gmail"
SCHED_LOGGER = "email_ingestion.scheduler"
ORG = "00000000-0000-0000-0000-0000000000b4"

#: One answer of the fake: it takes the request and gives the response.
Answer = Callable[[httpx.Request], httpx.Response]


# ── the fake Gmail ──────────────────────────────────────────────────────────


async def _no_auth_wait(*_a, **_k):
    """No sign-in wait (task 4211), so the loop syncs at once and reads no
    database."""
    return None


class _Gmail:
    """One fake Gmail API.

    Each request goes into ``seen`` as (method, path, params), in order. The
    path drops the prefix ``/gmail/v1/users/me``. ``profile`` and ``history``
    give their answers in order, and the last one repeats. ``listing``
    answers ``messages.list``. ``messages`` gives each message id its
    answers, in order, and the last one repeats. A message with no answer
    gets a 404."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, str, dict[str, list[str]]]] = []
        self.profile: list[Answer] = [_ok({"historyId": "500"})]
        self.history: list[Answer] = [_ok({"historyId": "500"})]
        self.listing: Answer = _ok({})
        self.messages: dict[str, list[Answer]] = {}
        self.user_labels: list[tuple[str, str]] = []

    def message(self, mid: str, *answers: Answer) -> None:
        self.messages[mid] = list(answers)

    def requests(self, path: str) -> list[dict[str, list[str]]]:
        """The params of each request to *path*, in order."""
        return [params for _, p, params in self.seen if p == path]

    def first(self, path: str) -> int:
        """The index in ``seen`` of the first request to *path*."""
        return next(i for i, (_, p, _) in enumerate(self.seen) if p == path)

    @staticmethod
    def _next(answers: list[Answer], request: httpx.Request) -> httpx.Response:
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        return answer(request)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix(API)
        params: dict[str, list[str]] = {}
        for key, value in request.url.params.multi_items():
            params.setdefault(key, []).append(value)
        self.seen.append((request.method, path, params))
        if path == "/profile":
            return self._next(self.profile, request)
        if path == "/history":
            return self._next(self.history, request)
        if path == "/labels":
            return httpx.Response(200, json={"labels": [
                {"id": lid, "name": name, "type": "user"}
                for lid, name in self.user_labels]})
        if path == "/messages":
            return self.listing(request)
        if path.startswith("/messages/"):
            answers = self.messages.get(path.rsplit("/", 1)[-1])
            if answers:
                return self._next(answers, request)
        return httpx.Response(404, json={"error": {"code": 404}})


def _ok(body: dict[str, Any]) -> Answer:
    return lambda _request: httpx.Response(200, json=body)


def _refuse(code: int, reason: str | None = None) -> Answer:
    """An error in the shape of the Gmail API."""
    errors = [{"domain": "global", "reason": reason}] if reason else []
    body = {"error": {"code": code, "message": "refused", "errors": errors}}
    headers = {"Retry-After": "0"} if code == 429 else {}
    return lambda _request: httpx.Response(code, json=body, headers=headers)


def _transport_error(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("the connection dropped", request=request)


def _message(mid: str, *labels: str, hours_ago: float = 1.0) -> dict[str, Any]:
    """A message in the shape of ``users.messages.get`` with ``format=full``.
    With no label it is archived mail."""
    data = base64.urlsafe_b64encode(b"hi").decode().rstrip("=")
    at = datetime.now(UTC) - timedelta(hours=hours_ago)
    return {
        "id": mid, "threadId": f"t-{mid}", "labelIds": list(labels),
        "snippet": "", "internalDate": str(int(at.timestamp() * 1000)),
        "payload": {"mimeType": "text/plain", "body": {"data": data},
                    "headers": [{"name": "Subject", "value": f"About {mid}"},
                                {"name": "From", "value": "Asha <asha@example.org>"},
                                {"name": "Message-ID", "value": f"<{mid}@example.org>"}]},
    }


def _pages(*pages: dict[str, Any]) -> Answer:
    """The pages of one history read. Each page but the last carries the
    ``nextPageToken`` of the next one: p2, p3 and so on."""
    def _answer(request: httpx.Request) -> httpx.Response:
        token = request.url.params.get("pageToken")
        index = int(token[1:]) - 1 if token else 0
        body = dict(pages[index])
        if index + 1 < len(pages):
            body["nextPageToken"] = f"p{index + 2}"
        return httpx.Response(200, json=body)
    return _answer


def _added(*ids: str) -> dict[str, Any]:
    return {"messagesAdded": [{"message": {"id": i}} for i in ids]}


def _deleted(*ids: str) -> dict[str, Any]:
    return {"messagesDeleted": [{"message": {"id": i}} for i in ids]}


def _labels_event(event: str, mid: str, *labels: str) -> dict[str, Any]:
    return {event: [{"message": {"id": mid}, "labelIds": list(labels)}]}


def _by_label(**ids: list[str]) -> Answer:
    """``messages.list`` that answers each ``labelIds`` with its ids. A list
    with no ``labelIds`` is the list of all mail, as Gmail gives it: each id
    of each label once. The import of EM-G5a sends that list."""
    def _answer(request: httpx.Request) -> httpx.Response:
        label = request.url.params.get("labelIds")
        found = (ids.get(label, []) if label
                 else list(dict.fromkeys(i for group in ids.values() for i in group)))
        return httpx.Response(200, json={"messages": [{"id": i} for i in found]})
    return _answer


class _Provider(GmailProvider):
    """A Gmail provider whose ``authenticate`` sends no request. So each
    request in ``seen`` is a call of the sync, in order."""

    async def authenticate(self) -> bool:
        return True


def _provider() -> _Provider:
    return _Provider({"access_token": "at-1", "refresh_token": "r-1"},
                     app=OAuthApp(client_id="cid", client_secret="secret"))


@pytest.fixture()
def fake(monkeypatch: pytest.MonkeyPatch) -> _Gmail:
    """Send each ``httpx.AsyncClient`` that the provider builds to one fake.
    ``_wait`` does not sleep."""
    service = _Gmail()
    transport = httpx.MockTransport(service.handle)
    real = httpx.AsyncClient

    def _client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = transport
        return real(*args, **kwargs)

    async def _no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(httpx, "AsyncClient", _client)
    monkeypatch.setattr(gmail_mod, "_wait", _no_sleep)
    return service


def _ids(result: SyncResult) -> list[str]:
    return [m.provider_message_id for m in result.messages]


def _by_id(result: SyncResult) -> dict[str, EmailMessage]:
    return {m.provider_message_id: m for m in result.messages}


# ── item 1: the seed ────────────────────────────────────────────────────────


async def test_a_sweep_with_no_cursor_seeds_from_get_profile_first(
        fake: _Gmail) -> None:
    """M1. The first request is ``users.getProfile``. The sweep runs after
    it, and the result carries the seed as the new cursor."""
    fake.profile = [_ok({"historyId": "500"})]
    fake.listing = _by_label(INBOX=["m1"])
    fake.message("m1", _ok(_message("m1", "INBOX")))

    result = await _provider().sync_messages()

    assert fake.seen[0][:2] == ("GET", "/profile")
    assert fake.first("/profile") < fake.first("/messages")
    assert result.new_history_id == "500"
    assert _ids(result) == ["m1"]
    assert fake.requests("/history") == []


async def test_a_failed_seed_still_sweeps_and_returns_no_cursor(
        fake: _Gmail, caplog: pytest.LogCaptureFixture) -> None:
    """A failed seed never stops new mail (owner answer Q2). The sweep
    lands the mail, and the next cycle seeds again."""
    fake.profile = [_refuse(500, "backendError")]
    fake.listing = _by_label(INBOX=["m1"])
    fake.message("m1", _ok(_message("m1", "INBOX")))

    with caplog.at_level(logging.WARNING, logger=LOGGER):
        result = await _provider().sync_messages()

    assert _ids(result) == ["m1"]
    assert result.new_history_id is None
    assert any(r.getMessage() == "gmail.seed_failed error=HTTPStatusError status=500"
               for r in caplog.records)


async def test_a_rate_limited_seed_fails_the_sync(fake: _Gmail) -> None:
    """A rate limit is no failed seed. It fails the sync (EM-G4a item 9)."""
    fake.profile = [_refuse(429, "rateLimitExceeded")]

    with pytest.raises(GmailRateLimited):
        await _provider().sync_messages()


@pytest.mark.parametrize("raw", [
    "garbage", '{"history_id": "x1"}', "{not json",
    '{"v":1,"folders":{}}', '{"v": 1, "held_cycles": 2}',
    "١٢", '{"v": 1, "history_id": "١٢"}', "[1, 2]",
], ids=["text", "json_id_not_digits", "broken_json", "outlook_shape",
        "json_with_no_history_id", "arabic_indic_digits",
        "json_arabic_indic_digits", "json_list"])
async def test_text_that_is_no_cursor_seeds_again(fake: _Gmail, raw: str) -> None:
    """Text that is neither a history id nor the JSON form is no cursor. The
    sync seeds again and sends nothing to ``history.list``. A JSON object
    with no ``history_id`` is no cursor (review round 1 F4). A history id
    is ASCII digits only, so "١٢" is no cursor (review round 1 F5)."""
    fake.profile = [_ok({"historyId": "777"})]

    result = await _provider().sync_messages(history_id=raw)

    assert result.new_history_id == "777"
    assert fake.requests("/history") == []


# ── item 2: every page, and the cursor of the last answer ───────────────────


async def test_history_reads_every_page(fake: _Gmail) -> None:
    """M2. The history read follows ``nextPageToken`` to the last page, and
    each page puts its messages into the fetch set. With a cursor,
    ``catch_up`` is unused (item 7): no ``messages.list`` runs."""
    fake.history = [_pages({"historyId": "110", "history": [_added("m1")]},
                           {"historyId": "120", "history": [_added("m2")]},
                           {"historyId": "130", "history": [_added("m3")]})]
    for mid in ("m1", "m2", "m3"):
        fake.message(mid, _ok(_message(mid, "INBOX")))

    result = await _provider().sync_messages(
        history_id="100", catch_up=datetime.now(UTC) - timedelta(days=30),
        since=datetime.now(UTC) - timedelta(days=60))

    assert [p.get("pageToken") for p in fake.requests("/history")] == [
        None, ["p2"], ["p3"]]
    assert all(p["startHistoryId"] == ["100"] for p in fake.requests("/history"))
    assert _ids(result) == ["m1", "m2", "m3"]
    assert result.messages_synced == 3
    assert fake.requests("/messages") == []
    assert fake.requests("/profile") == []


async def test_the_new_cursor_is_the_id_of_the_answer_of_a_one_page_read(
        fake: _Gmail) -> None:
    """M6, as amended by EM-G4b-f1 fix round 1 (D-G4b-f1-4). A read of one
    page ends at the ``historyId`` of its answer, as before. A read of three
    pages with no record ends at the ``historyId`` of the FIRST answer, never
    of the last: the later id can be past a change that no page carried."""
    fake.history = [_ok({"historyId": "130", "history": []})]
    one_page = await _provider().sync_messages(history_id="100")
    fake.history = [_pages({"historyId": "110", "history": []},
                           {"historyId": "120", "history": []},
                           {"historyId": "130", "history": []})]
    three_pages = await _provider().sync_messages(history_id="100")

    assert one_page.new_history_id == "130"
    assert three_pages.new_history_id == "110"


# ── item 3: the label events ────────────────────────────────────────────────


async def test_inbox_removed_in_gmail_files_the_row_as_archive(
        fake: _Gmail) -> None:
    """M3. An archive in Gmail removes INBOX. The event fetches the message
    in full, and the parse files it as ``archive``."""
    fake.history = [_ok({"historyId": "120", "history": [
        _labels_event("labelsRemoved", "m1", "INBOX")]})]
    fake.message("m1", _ok(_message("m1")))

    result = await _provider().sync_messages(history_id="100")

    assert _by_id(result)["m1"].folder == "archive"
    assert result.new_history_id == "120"


async def test_unread_removed_in_gmail_marks_the_row_read(fake: _Gmail) -> None:
    """M3. A read mark in Gmail removes UNREAD. A star adds STARRED."""
    fake.history = [_ok({"historyId": "120", "history": [
        _labels_event("labelsRemoved", "m1", "UNREAD"),
        _labels_event("labelsAdded", "m1", "STARRED")]})]
    fake.message("m1", _ok(_message("m1", "INBOX", "STARRED")))

    result = await _provider().sync_messages(history_id="100")

    msg = _by_id(result)["m1"]
    assert msg.is_read is True and msg.is_starred is True
    assert fake.requests("/messages/m1") == [{"format": ["full"]}], (
        "two events of one message fetched it twice, or not in full")


async def test_a_user_label_added_in_gmail_reaches_categories(
        fake: _Gmail) -> None:
    """M3. A user label added in Gmail goes to ``categories``."""
    fake.user_labels = [("Label_7", "Clients")]
    fake.history = [_ok({"historyId": "120", "history": [
        _labels_event("labelsAdded", "m1", "Label_7")]})]
    fake.message("m1", _ok(_message("m1", "INBOX", "Label_7")))

    result = await _provider().sync_messages(history_id="100")

    assert _by_id(result)["m1"].categories == ["Clients"]


async def test_a_deleted_message_is_a_marker_and_is_not_fetched(
        fake: _Gmail) -> None:
    """Item 4. ``messagesDeleted`` gives a ``[DELETED]`` marker. A message
    added and deleted in one read has nothing to fetch."""
    fake.history = [_ok({"historyId": "120", "history": [
        _added("m1", "m2"), _deleted("m1")]})]
    fake.message("m2", _ok(_message("m2", "INBOX")))

    result = await _provider().sync_messages(history_id="100")

    assert [(m.provider_message_id, m.subject) for m in result.messages] == [
        ("m1", "[DELETED]"), ("m2", "About m2")]
    assert fake.requests("/messages/m1") == []
    assert result.messages_synced == 2
    assert result.new_history_id == "120"


# ── EM-G4b-f1: the cursor moves at each page ────────────────────────────────
# Spec §12.3.12.2. The EM-G4b case
# ``test_a_rate_limit_on_a_later_history_page_fails_the_sync`` inverts. It is
# now ``test_a_rate_limit_on_a_later_page_keeps_the_finished_pages``.

#: The ``historyId`` that Gmail gives in each answer: the id of the whole
#: mailbox, past the records of every page (D-G4b-f1-4).
MAILBOX_ID = "190"


def _record(rid: str, **events: Any) -> dict[str, Any]:
    """One history record with its ``id``, as Gmail gives it."""
    return {"id": rid, **events}


def _three_pages() -> list[dict[str, Any]]:
    """Three pages. Page 1 ends at record 107, page 2 at 125, and page 3 at
    140. Each answer carries ``MAILBOX_ID``."""
    return [
        {"historyId": MAILBOX_ID, "history": [
            _record("101", **_added("m1")), _record("107", **_added("m1b"))]},
        {"historyId": MAILBOX_ID, "history": [_record("125", **_added("m2"))]},
        {"historyId": MAILBOX_ID, "history": [_record("140", **_added("m3"))]},
    ]


def _limit_on(page: int, *pages: dict[str, Any]) -> Answer:
    """The pages of ``_pages``, with a 429 on each try of page *page*."""
    answer = _pages(*pages)
    token = f"p{page}" if page > 1 else None

    def _answer(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("pageToken") == token:
            return _refuse(429, "rateLimitExceeded")(request)
        return answer(request)
    return _answer


def _serve(fake: _Gmail, *ids: str) -> None:
    for mid in ids:
        fake.message(mid, _ok(_message(mid, "INBOX")))


async def test_a_rate_limit_on_a_later_page_keeps_the_finished_pages(
        fake: _Gmail, caplog: pytest.LogCaptureFixture) -> None:
    """Acceptance 1, M3 (D-G4b-f1-2). A rate limit on page 3 of 3 ends the
    read with pages 1 and 2 kept. The cursor is the ``id`` of the last
    record of page 2, ``rate_limited`` is True, and the log line counts the
    finished pages with no message id."""
    fake.history = [_limit_on(3, *_three_pages())]
    _serve(fake, "m1", "m1b", "m2", "m3")

    with caplog.at_level(logging.WARNING, logger=LOGGER):
        result = await _provider().sync_messages(history_id="100")

    assert _ids(result) == ["m1", "m1b", "m2"]
    assert result.messages_synced == 3
    assert result.new_history_id == "125"
    assert result.rate_limited is True
    assert result.errors == []
    assert fake.requests("/messages/m3") == []
    lines = [r.getMessage() for r in caplog.records
             if r.getMessage().startswith("gmail.history_partial")]
    assert lines == ["gmail.history_partial pages=2"]


@pytest.mark.parametrize("where", ["history", "fetch"])
async def test_a_rate_limit_on_the_first_page_stops_the_cycle(
        fake: _Gmail, cycle: SimpleNamespace, where: str) -> None:
    """Acceptance 2 (D-G4b-f1-3). A rate limit on page 1, from
    ``history.list`` or from a fetch of page 1, raises. No page finished,
    so phase (d) writes no cursor. The account shows no error, and the next
    cycle comes soon (EM-G4b-f3)."""
    if where == "history":
        fake.history = [_limit_on(1, *_three_pages())]
    else:
        fake.history = [_pages(*_three_pages())]
        _serve(fake, "m1")
        fake.message("m1b", _refuse(429, "rateLimitExceeded"))

    with pytest.raises(GmailRateLimited):
        await _provider().sync_messages(history_id="100")
    res = await cycle.run(_row(last_history_id="100"))

    assert res == {"synced": 0, "resume_soon": True}
    assert cycle.phase_d() == []
    assert _shows_no_error(cycle)


async def test_each_page_is_fetched_before_the_next_page_is_read(
        fake: _Gmail) -> None:
    """Acceptance 3, M2 (D-G4b-f1-1). The fake sees page 1, then its
    fetches, then page 2, then its fetches, then page 3. The parse reads
    ``/labels`` once for the names of the user labels, so the order leaves
    it out."""
    fake.history = [_pages(*_three_pages())]
    _serve(fake, "m1", "m1b", "m2", "m3")

    await _provider().sync_messages(history_id="100")

    assert [path for _, path, _ in fake.seen if path != "/labels"] == [
        "/history", "/messages/m1", "/messages/m1b",
        "/history", "/messages/m2",
        "/history", "/messages/m3"]


async def test_the_page_cursor_is_the_last_record_id_not_the_answer_history_id(
        fake: _Gmail) -> None:
    """Acceptance 1, M1 (D-G4b-f1-4). Page 1 has three records, and its
    answer gives the ``historyId`` of the whole mailbox. A rate limit on
    page 2 leaves the cursor at the LAST record of page 1. The ``historyId``
    of the answer is past page 2, so a cursor set to it loses page 2 (GM-17).
    A complete read still ends at the ``historyId`` of the last answer."""
    pages = [{"historyId": MAILBOX_ID, "history": [
                 _record("101", **_added("m1")), _record("104"),
                 _record("107", **_added("m1b"))]},
             {"historyId": MAILBOX_ID, "history": [_record("125", **_added("m2"))]}]
    _serve(fake, "m1", "m1b", "m2")

    fake.history = [_limit_on(2, *pages)]
    partial = await _provider().sync_messages(history_id="100")
    fake.history = [_pages(*pages)]
    complete = await _provider().sync_messages(history_id="100")

    assert partial.new_history_id == "107"
    assert complete.new_history_id == MAILBOX_ID
    assert complete.rate_limited is False


async def test_a_rate_limit_inside_a_page_drops_the_fetches_of_that_page(
        fake: _Gmail) -> None:
    """The choice of the auditor note P3 (2026-10-12). A rate limit on a
    fetch of page 3 comes after another fetch of page 3 landed. The result
    holds pages 1 and 2 only: the fetch that landed and the marker of page 3
    drop, because the cursor stays at the end of page 2 and the next cycle
    reads page 3 again (D-G4b-f1-7)."""
    pages = _three_pages()
    pages[2] = {"historyId": MAILBOX_ID, "history": [
        _record("131", **_deleted("gone")), _record("140", **_added("m3", "m4"))]}
    fake.history = [_pages(*pages)]
    _serve(fake, "m1", "m1b", "m2", "m3")
    fake.message("m4", _refuse(429, "rateLimitExceeded"))

    result = await _provider().sync_messages(history_id="100")

    assert fake.requests("/messages/m3") == [{"format": ["full"]}]
    assert _ids(result) == ["m1", "m1b", "m2"]
    assert result.messages_synced == 3
    assert result.new_history_id == "125"
    assert result.rate_limited is True


async def test_a_later_page_fetches_again_a_message_that_an_earlier_page_fetched(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Fix round 1 (a), the amendment of scope item 2. Page 1 adds m1, and
    page 2 removes INBOX and UNREAD from it and stars it. The read lasts
    minutes, so the events of page 2 can be newer than the fetch of page 1.
    m1 is fetched again on page 2, once although page 2 names it two times,
    and the upsert ends at the newer state. A message that page 1 deleted
    gets one marker and no fetch."""
    pages = [{"historyId": MAILBOX_ID, "history": [
                 _record("101", **_added("m1")), _record("102", **_deleted("d1"))]},
             {"historyId": MAILBOX_ID, "history": [
                 _record("125", **_labels_event(
                     "labelsRemoved", "m1", "INBOX", "UNREAD")),
                 _record("126", **_labels_event("labelsAdded", "m1", "STARRED")),
                 _record("127", **_labels_event("labelsAdded", "d1", "STARRED")),
                 _record("128", **_deleted("d1"))]}]
    fake.history = [_pages(*pages)]
    fake.message("m1", _ok(_message("m1", "INBOX", "UNREAD")),
                 _ok(_message("m1", "STARRED")))

    res = await cycle.run(_row(last_history_id="100"))

    assert "error" not in res, res
    history = [i for i, (_, p, _) in enumerate(fake.seen) if p == "/history"]
    fetches = [i for i, (_, p, _) in enumerate(fake.seen) if p == "/messages/m1"]
    assert len(fetches) == 2
    assert fetches[0] < history[1] < fetches[1]
    assert fake.requests("/messages/d1") == []
    assert [(m.folder, m.is_read, m.is_starred) for m in cycle.upserts
            if m.provider_message_id == "m1"] == [
        ("inbox", False, False), ("archive", True, True)]
    # One marker of d1 writes two statements: the draft delete and the move
    # to TRASH.
    assert len([p for _, p in cycle.log if p.get("provider_id") == "d1"]) == 2


@pytest.mark.parametrize(("last_record", "end"), [
    ("150", "150"), ("80", "100")], ids=["a_record_past_the_first_answer",
                                        "no_record_past_the_first_answer"])
async def test_the_end_of_a_long_read_is_never_past_the_first_answer(
        fake: _Gmail, last_record: str, end: str) -> None:
    """Fix round 1 (b), the amendment of D-G4b-f1-4. Page 1 answers
    ``historyId`` 100 and the last page answers 200. A change between the
    two reads that no page carried can sit between them, so the cursor must
    not reach 200. It ends at the larger of the first answer and the last
    record that the read saw."""
    fake.history = [_pages(
        {"historyId": "100", "history": [_record("60", **_added("m1")),
                                         _record("70")]},
        {"historyId": "200", "history": [_record(last_record, **_added("m2"))]})]
    _serve(fake, "m1", "m2")

    result = await _provider().sync_messages(history_id="50")

    assert result.new_history_id == end
    assert _ids(result) == ["m1", "m2"]


async def test_a_stale_cursor_on_a_later_page_keeps_the_finished_pages(
        fake: _Gmail) -> None:
    """Scope item 6. Page 2 answers 404. The reset sweep runs, and the
    messages of page 1 stay in its result."""
    first = _pages(*_three_pages())

    def _answer(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("pageToken"):
            return _refuse(404, "notFound")(request)
        return first(request)

    fake.history = [_answer]
    fake.profile = [_ok({"historyId": "900"})]
    fake.listing = _ok({"messages": [{"id": "s1"}]})
    _serve(fake, "m1", "m1b", "s1")

    result = await _provider().sync_messages(history_id="100")

    assert _ids(result) == ["m1", "m1b", "s1"]
    assert result.cursor_reset is True
    assert result.new_history_id == "900"
    assert result.rate_limited is False


async def test_a_5xx_on_page_two_holds_the_cursor_at_the_end_of_page_one(
        fake: _Gmail) -> None:
    """Acceptance 4, M5 (D-G4b-f1-5). A 5xx on the fetch of page 2 of 3
    holds the cursor at the end of page 1, in the JSON form with
    ``held_cycles`` 1. The read goes on, and the message of page 3 lands."""
    fake.history = [_pages(*_three_pages())]
    _serve(fake, "m1", "m1b", "m3")
    fake.message("m2", _refuse(503, "backendError"))

    result = await _provider().sync_messages(history_id="100")

    assert _ids(result) == ["m1", "m1b", "m3"]
    assert json.loads(result.new_history_id) == {
        "v": 1, "history_id": "107", "held_cycles": 1}
    assert result.errors == [
        "gmail.fetch_failed id=m2 error=HTTPStatusError status=503"]


async def test_the_held_page_cursor_still_passes_after_three_cycles(
        fake: _Gmail) -> None:
    """Acceptance 5. m2 on page 2 fails on each cycle. The first cycles
    hold the cursor at the end of page 1, and the next cycle reads from
    there. On cycle ``GMAIL_FETCH_HOLD_CYCLES`` the cursor moves to the last
    answer, and m2 gets ``gmail.fetch_abandoned``."""
    fake.history = [_pages(*_three_pages())]
    _serve(fake, "m1", "m1b", "m3")
    fake.message("m2", _refuse(500, "backendError"))
    cursor = "100"
    cursors: list[Any] = []

    for _ in range(GMAIL_FETCH_HOLD_CYCLES):
        result = await _provider().sync_messages(history_id=cursor)
        cursor = result.new_history_id
        cursors.append(cursor)

    assert [json.loads(c) for c in cursors[:-1]] == [
        {"v": 1, "history_id": "107", "held_cycles": k}
        for k in range(1, GMAIL_FETCH_HOLD_CYCLES)]
    assert cursors[-1] == MAILBOX_ID
    starts = [p["startHistoryId"] for p in fake.requests("/history")
              if "pageToken" not in p]
    assert starts == [["100"]] + [["107"]] * (GMAIL_FETCH_HOLD_CYCLES - 1)
    assert [e for e in result.errors if e.startswith("gmail.fetch_abandoned")] == [
        f"gmail.fetch_abandoned id=m2 held_cycles={GMAIL_FETCH_HOLD_CYCLES}"]


# ── items 5 and 6, E-B1: a stale cursor ─────────────────────────────────────


async def test_a_stale_cursor_reseeds_and_sweeps_back_to_the_watermark(
        fake: _Gmail) -> None:
    """M4. A 404 from ``history.list`` is no failure. The provider seeds
    FIRST, then lists all mail with ``after:`` the watermark in epoch
    seconds, ``includeSpamTrash`` and no ``labelIds``. A complete sweep
    returns the seed as the new cursor."""
    fake.history = [_refuse(404, "notFound")]
    fake.profile = [_ok({"historyId": "900"})]
    fake.listing = _pages({"messages": [{"id": "m1"}]},
                          {"messages": [{"id": "m2"}]})
    fake.message("m1", _ok(_message("m1", "INBOX")))
    fake.message("m2", _ok(_message("m2")))
    watermark = datetime(2026, 9, 20, 8, 0, tzinfo=UTC)
    floor = datetime(2026, 6, 1, tzinfo=UTC)

    result = await _provider().sync_messages(
        history_id="100", catch_up=watermark, since=floor)

    assert fake.first("/history") < fake.first("/profile") < fake.first("/messages")
    [first, second] = fake.requests("/messages")
    assert first == {"maxResults": ["100"], "includeSpamTrash": ["true"],
                     "q": [f"after:{int(watermark.timestamp())}"]}
    assert second["pageToken"] == ["p2"]
    assert _ids(result) == ["m1", "m2"]
    assert result.new_history_id == "900"
    assert result.reseed_history_id == "900"
    assert result.catch_up_incomplete is False


@pytest.mark.parametrize(("catch_up", "since", "after"), [
    (None, datetime(2026, 6, 1, tzinfo=UTC), datetime(2026, 6, 1, tzinfo=UTC)),
    (datetime(2026, 5, 1, tzinfo=UTC), datetime(2026, 6, 1, tzinfo=UTC),
     datetime(2026, 6, 1, tzinfo=UTC)),
    (None, None, None),
], ids=["no_watermark_uses_the_floor", "the_floor_binds", "neither"])
async def test_the_reset_sweep_reads_back_to_the_later_of_watermark_and_floor(
        fake: _Gmail, catch_up: datetime | None, since: datetime | None,
        after: datetime | None) -> None:
    """Item 6. With no watermark, the sweep uses the floor. The floor binds
    each sync (EM-T6a), so an older watermark gives way to it."""
    fake.history = [_refuse(404, "notFound")]

    await _provider().sync_messages(history_id="100", catch_up=catch_up,
                                    since=since)

    [params] = fake.requests("/messages")
    assert params.get("q") == (None if after is None
                               else [f"after:{int(after.timestamp())}"])
    assert "labelIds" not in params


async def test_a_short_reset_sweep_keeps_the_stale_cursor(fake: _Gmail) -> None:
    """M7 (E-B1). The sweep reads ``DEEP_SYNC_MAX_PAGES`` pages at most. At
    the cap it returns no new cursor, so the stale one stays. It keeps what
    it read, and it marks the catch-up short."""
    fake.history = [_refuse(404, "notFound")]
    fake.profile = [_ok({"historyId": "900"})]

    def _endless(request: httpx.Request) -> httpx.Response:
        token = request.url.params.get("pageToken")
        n = int(token[1:]) if token else 1
        return httpx.Response(200, json={"messages": [], "nextPageToken": f"p{n + 1}"})

    fake.listing = _endless

    result = await _provider().sync_messages(history_id="100")

    assert len(fake.requests("/messages")) == GmailProvider.DEEP_SYNC_MAX_PAGES
    assert result.new_history_id is None
    assert result.reseed_history_id == "900"
    assert result.catch_up_incomplete is True
    assert result.catch_up_folders == [GMAIL_RESET_SWEEP_NAME]


@pytest.mark.parametrize("failure", ["page", "fetch", "seed"])
async def test_a_reset_sweep_with_a_failure_is_short(
        fake: _Gmail, failure: str) -> None:
    """E-B1. A page that fails, a fetch that a later cycle can fix, and a
    failed seed each make the sweep short. The mail that it read lands."""
    fake.history = [_refuse(404, "notFound")]
    fake.profile = [_refuse(500) if failure == "seed"
                    else _ok({"historyId": "900"})]
    page_two = _refuse(500) if failure == "page" else _ok({"messages": [{"id": "m2"}]})

    def _listing(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("pageToken"):
            return page_two(request)
        return httpx.Response(200, json={"messages": [{"id": "m1"}],
                                         "nextPageToken": "p2"})

    fake.listing = _listing
    fake.message("m1", _ok(_message("m1", "INBOX")))
    fake.message("m2", _refuse(503) if failure == "fetch"
                 else _ok(_message("m2", "INBOX")))

    result = await _provider().sync_messages(history_id="100")

    assert "m1" in _ids(result)
    assert result.new_history_id is None
    assert result.catch_up_incomplete is True


# ── EM-G4a-f2: a failed fetch on the history path ───────────────────────────


def _one_change(fake: _Gmail, last_id: str = "120") -> None:
    fake.history = [_ok({"historyId": last_id, "history": [_added("m1", "m2")]})]
    fake.message("m1", _ok(_message("m1", "INBOX")))


async def test_a_5xx_fetch_keeps_the_old_cursor(fake: _Gmail) -> None:
    """M21. A fetch that fails with a 5xx keeps the OLD position, so the
    next cycle reads the message again. The other message still syncs, and
    the failed fetch leaves its record."""
    _one_change(fake)
    fake.message("m2", _refuse(503, "backendError"))

    result = await _provider().sync_messages(history_id="100")

    assert _ids(result) == ["m1"]
    assert json.loads(result.new_history_id) == {
        "v": 1, "history_id": "100", "held_cycles": 1}
    assert result.errors == [
        "gmail.fetch_failed id=m2 error=HTTPStatusError status=503"]


async def test_a_transport_error_holds_the_cursor(fake: _Gmail) -> None:
    """A transport error is a failure that a later cycle can fix, as a 5xx
    is."""
    _one_change(fake)
    fake.message("m2", _transport_error)

    result = await _provider().sync_messages(history_id="100")

    assert json.loads(result.new_history_id)["held_cycles"] == 1


async def test_a_held_cursor_holds_no_message_id(fake: _Gmail) -> None:
    """M24 (review round 1 F7). 150 fetches fail in one cycle, and the held
    cursor keeps its three keys. It stores no message id, so its size never
    grows."""
    ids = [f"x{i}" for i in range(150)]
    fake.history = [_ok({"historyId": "120", "history": [_added(*ids)]})]
    for mid in ids:
        fake.message(mid, _refuse(503))

    result = await _provider().sync_messages(history_id="100")

    assert json.loads(result.new_history_id) == {
        "v": 1, "history_id": "100", "held_cycles": 1}
    assert len(result.new_history_id) < 64
    assert len(result.errors) == 150


def _no_id(_request: httpx.Request) -> httpx.Response:
    """A body that fails the parse."""
    raw = _message("m2", "INBOX")
    del raw["id"]
    return httpx.Response(200, json=raw)


@pytest.mark.parametrize("answer", [
    _refuse(404, "notFound"), _refuse(400, "invalidArgument"), _no_id,
], ids=["gone", "refused", "parse"])
async def test_a_failure_that_stays_does_not_hold_the_cursor(
        fake: _Gmail, answer: Answer) -> None:
    """A 404 means that the message is gone, and a 4xx or a parse error
    stays the same. Each leaves its record, and the cursor moves on."""
    _one_change(fake)
    fake.message("m2", answer)

    result = await _provider().sync_messages(history_id="100")

    assert result.new_history_id == "120"
    assert len(result.errors) == 1 and result.errors[0].startswith(
        "gmail.fetch_failed id=m2 ")


async def test_a_message_that_fails_three_cycles_is_passed_and_recorded(
        fake: _Gmail, caplog: pytest.LogCaptureFixture) -> None:
    """M22. The same message fails ``GMAIL_FETCH_HOLD_CYCLES`` cycles in a
    row. The first cycles hold the cursor. The last one passes the message,
    logs it and records it, so one bad message cannot stall the mailbox."""
    _one_change(fake)
    fake.message("m2", _refuse(500, "backendError"))
    cursor = "100"
    seen: list[Any] = []

    with caplog.at_level(logging.WARNING, logger=LOGGER):
        for _ in range(GMAIL_FETCH_HOLD_CYCLES):
            result = await _provider().sync_messages(history_id=cursor)
            cursor = result.new_history_id
            seen.append(cursor)

    assert [json.loads(c)["held_cycles"] for c in seen[:-1]] == list(
        range(1, GMAIL_FETCH_HOLD_CYCLES))
    assert seen[-1] == "120"
    assert result.errors == [
        "gmail.fetch_failed id=m2 error=HTTPStatusError status=500",
        f"gmail.fetch_abandoned id=m2 held_cycles={GMAIL_FETCH_HOLD_CYCLES}"]
    logged = [r.getMessage() for r in caplog.records
              if r.getMessage().startswith("gmail.fetch_abandoned")]
    assert logged == [
        f"gmail.fetch_abandoned message_id=m2 held_cycles={GMAIL_FETCH_HOLD_CYCLES}"]
    for line in [*result.errors, *logged]:
        assert "@" not in line and "About" not in line


async def test_a_new_failure_each_cycle_cannot_hold_the_cursor_longer(
        fake: _Gmail) -> None:
    """M23 (review round 1 F1). m2 fails on each cycle, and a NEW message
    fails on each cycle too. The count belongs to the cursor, so the cursor
    moves on at cycle ``GMAIL_FETCH_HOLD_CYCLES`` and records both messages
    that still fail. A count for each message held the cursor with no end."""
    fake.history = [
        _ok({"historyId": "120", "history": [_added("m2", f"n{k}")]})
        for k in range(1, GMAIL_FETCH_HOLD_CYCLES + 1)]
    fake.message("m2", _refuse(500))
    for k in range(1, GMAIL_FETCH_HOLD_CYCLES + 1):
        fake.message(f"n{k}", _refuse(503))
    cursor = "100"
    cursors: list[Any] = []

    for _ in range(GMAIL_FETCH_HOLD_CYCLES):
        result = await _provider().sync_messages(history_id=cursor)
        cursor = result.new_history_id
        cursors.append(cursor)

    assert [json.loads(c)["held_cycles"] for c in cursors[:-1]] == [1, 2]
    assert cursors[-1] == "120"
    last = f"n{GMAIL_FETCH_HOLD_CYCLES}"
    assert [e for e in result.errors if e.startswith("gmail.fetch_abandoned")] == [
        f"gmail.fetch_abandoned id=m2 held_cycles={GMAIL_FETCH_HOLD_CYCLES}",
        f"gmail.fetch_abandoned id={last} held_cycles={GMAIL_FETCH_HOLD_CYCLES}"]


async def test_a_message_that_recovers_drops_out_of_the_count(
        fake: _Gmail) -> None:
    """A message that succeeds on the next cycle drops out of the count, and
    the cursor moves on."""
    _one_change(fake)
    fake.message("m2", _refuse(500), _ok(_message("m2", "INBOX")))

    held = await _provider().sync_messages(history_id="100")
    again = await _provider().sync_messages(history_id=held.new_history_id)

    assert json.loads(held.new_history_id)["held_cycles"] == 1
    assert again.new_history_id == "120"
    assert sorted(_ids(again)) == ["m1", "m2"]
    assert again.errors == []
    assert fake.requests("/history")[1]["startHistoryId"] == ["100"]


# ── the scheduler, hermetic ─────────────────────────────────────────────────


def _flat(stmt: Any) -> str:
    return " ".join(str(stmt).split())


class _Res:
    def __init__(self, row: Any) -> None:
        self.row = row

    def fetchone(self) -> Any:
        return self.row

    def fetchall(self) -> list[Any]:
        return []

    def scalar(self) -> Any:
        return None


def _row(**over: Any) -> SimpleNamespace:
    now = datetime.now(UTC)
    base = dict(id="acc-1", provider="gmail", credentials_encrypted="x",
                last_history_id=None, sync_interval_secs=300,
                initial_sync_done=True, import_since=now - timedelta(days=30),
                import_reached_at=None, import_count=None,
                last_synced_at=now - timedelta(days=10), created_at=now,
                db_now=now, categories=[])
    base.update(over)
    return SimpleNamespace(**base)


@pytest.fixture()
def cycle(monkeypatch: pytest.MonkeyPatch, fake: _Gmail) -> SimpleNamespace:
    """Run ``_sync_account`` on fake sessions with a real Gmail provider on
    the fake. ``log`` holds each statement with its params."""
    log: list[tuple[str, dict[str, Any]]] = []
    upserts: list[EmailMessage] = []

    async def _upsert(db: Any, account_id: str, msg: EmailMessage, *,
                      reclaim: bool = False) -> None:
        upserts.append(msg)

    async def _noop(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    monkeypatch.setattr(sched, "upsert_message", _upsert)
    monkeypatch.setattr(sched, "run_label_learn_hook", _noop)
    monkeypatch.setattr(sched, "_catch_up_misses", {})
    monkeypatch.setattr(sched, "_catch_up_abandoned", set())
    monkeypatch.setattr(sched, "_rate_limit_since", {})
    monkeypatch.setattr(gmail_mod, "_gmail_next_slot", {})
    providers: list[GmailProvider] = []

    async def _run(row: SimpleNamespace, account: str = "acc-1",
                   **kw: Any) -> dict[str, Any]:
        @asynccontextmanager
        async def _ts(org: Any = None):
            class _Db:
                async def execute(self, stmt: Any, params: Any = None,
                                  *_a: Any, **_k: Any) -> _Res:
                    log.append((_flat(stmt), dict(params or {})))
                    return _Res(row)
            yield _Db()

        provider = _provider()
        providers.append(provider)
        monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
        monkeypatch.setattr(sched, "tenant_session", _ts)
        return await sched._sync_account(account, organization_id=ORG, **kw)

    def _phase_d() -> list[dict[str, Any]]:
        return [p for sql, p in log if "last_history_id = COALESCE" in sql]

    return SimpleNamespace(run=_run, log=log, upserts=upserts, phase_d=_phase_d,
                           providers=providers)


async def test_the_first_import_seeds_before_it_imports(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """M19 (E-B3). With no cursor, the seed comes BEFORE the import. The
    sweep of the same cycle reads the history from the seed, so an archive
    made in Gmail during the import reaches the row."""
    fake.profile = [_ok({"historyId": "500"})]
    fake.listing = _by_label(INBOX=["m1"])
    fake.message("m1", _ok(_message("m1", "INBOX")), _ok(_message("m1")))
    fake.history = [_ok({"historyId": "510", "history": [
        _labels_event("labelsRemoved", "m1", "INBOX")]})]

    res = await cycle.run(_row(initial_sync_done=False, last_synced_at=None))

    assert "error" not in res, res
    assert fake.first("/profile") < fake.first("/messages"), (
        "the seed came after the import")
    assert [p["startHistoryId"] for p in fake.requests("/history")] == [["500"]]
    assert [(m.provider_message_id, m.folder) for m in cycle.upserts] == [
        ("m1", "inbox"), ("m1", "archive")]
    assert [p["history_id"] for p in cycle.phase_d()] == ["510"]
    assert res["history_id"] == "510"


async def test_a_failed_seed_before_the_import_still_imports(
        fake: _Gmail, cycle: SimpleNamespace,
        caplog: pytest.LogCaptureFixture) -> None:
    """A failed seed never stops new mail (owner answer Q2). The import and
    the sweep run, and the cycle stores no cursor."""
    fake.profile = [_refuse(500)]
    fake.listing = _by_label(INBOX=["m1"])
    fake.message("m1", _ok(_message("m1", "INBOX")))

    with caplog.at_level(logging.WARNING, logger=SCHED_LOGGER):
        res = await cycle.run(_row(initial_sync_done=False, last_synced_at=None))

    assert "error" not in res, res
    assert "m1" in [m.provider_message_id for m in cycle.upserts]
    assert [p["history_id"] for p in cycle.phase_d()] == [None]
    assert any(r.getMessage() == "sync.seed_failed account=acc-1 error=HTTPStatusError"
               for r in caplog.records)


async def test_a_resync_replaces_the_cursor_after_its_import(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Item 11, amended by task 6952. A Resync takes a new seed before the
    import, and stores it when the import read everything. The sweep reads
    from the new seed, not from the old cursor."""
    fake.profile = [_ok({"historyId": "800"})]
    fake.history = [_ok({"historyId": "805"})]

    res = await cycle.run(_row(last_history_id="100"), deep=True,
                          reset_cursor=True)

    assert "error" not in res, res
    assert [p["seed"] for sql, p in cycle.log
            if "SET last_history_id = :seed" in sql] == ["800"]
    assert [p["startHistoryId"] for p in fake.requests("/history")] == [["800"]]
    assert [p["history_id"] for p in cycle.phase_d()] == ["805"]


@pytest.mark.parametrize("provider", [
    OutlookProvider({"access_token": "at"}),
    IMAPProvider({"host": "imap.example.org", "username": "u", "password": "p"}),
], ids=["outlook", "imap"])
async def test_a_provider_with_no_cursor_gets_no_seed(provider: Any) -> None:
    """E-B3. Outlook and IMAP keep the default of the base class, so the
    value that the import passes on does not change."""
    assert await sched._seed_before_import("acc-1", provider, None) is None
    assert await sched._seed_before_import("acc-1", provider, "") == ""
    assert await sched._seed_before_import("acc-1", provider, "7:9") == "7:9"


async def test_a_complete_reset_sweep_writes_the_seed(
        fake: _Gmail, cycle: SimpleNamespace,
        caplog: pytest.LogCaptureFixture) -> None:
    """Items 5 and 11. A stale cursor seeds again, the sweep reads to the
    end, and phase (d) writes the seed. The log names the mailbox."""
    fake.history = [_refuse(404, "notFound")]
    fake.profile = [_ok({"historyId": "900"})]
    fake.listing = _ok({"messages": [{"id": "m1"}]})
    fake.message("m1", _ok(_message("m1", "INBOX")))

    with caplog.at_level(logging.WARNING, logger=SCHED_LOGGER):
        res = await cycle.run(_row(last_history_id="100"))

    assert "error" not in res, res
    [phase_d] = cycle.phase_d()
    assert phase_d["history_id"] == "900"
    assert phase_d["keep_watermark"] is False
    assert any(r.getMessage()
               == "gmail.history_reset account=acc-1 complete=True seeded=True"
               for r in caplog.records)


async def test_a_spent_rate_limit_on_the_seed_stops_the_cycle_before_the_import(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """M25 (review round 1 F2). A 429 on each of the 3 tries of the seed is
    no failed seed. The cycle stops before the import sends a request, and
    phase (d) writes nothing (EM-G4a item 9). The next cycle comes soon
    (EM-G4b-f3)."""
    fake.profile = [_refuse(429, "rateLimitExceeded")]
    fake.listing = _by_label(INBOX=["m1"])

    res = await cycle.run(_row(initial_sync_done=False, last_synced_at=None))

    assert res == {"synced": 0, "resume_soon": True}
    assert [path for _, path, _ in fake.seen] == ["/profile"] * 3
    assert cycle.phase_d() == []
    assert _shows_no_error(cycle)


async def test_a_failed_reseed_logs_the_mailbox_and_backs_the_loop_off(
        fake: _Gmail, cycle: SimpleNamespace,
        caplog: pytest.LogCaptureFixture) -> None:
    """M26 (review round 1 F6). The mailbox holds a sticky abandon, and the
    seed of the reset fails. The scheduler logs the reset and the failed
    reseed with the mailbox id. The cycle counts as a soft failure, so the
    loop backs off and does not sweep at each interval."""
    fake.history = [_refuse(404, "notFound")]
    fake.profile = [_refuse(500)]
    fake.listing = _ok({"messages": []})
    sched._catch_up_abandoned.add("acc-1")

    with caplog.at_level(logging.WARNING, logger=SCHED_LOGGER):
        res = await cycle.run(_row(last_history_id="100"), from_loop=True)

    assert res.get("catch_up_incomplete") is True, res
    assert [w["history_id"] for w in cycle.phase_d()] == [None]
    lines = [r.getMessage() for r in caplog.records]
    assert "gmail.history_reset account=acc-1 complete=False seeded=False" in lines
    assert "gmail.reseed_failed account=acc-1" in lines


async def test_a_partial_cycle_keeps_the_watermark_and_backs_off(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Scope item 5 (D-G4b-f1-2), hermetic. A rate limit on page 3 is no
    error. Phase (d) writes the page-2 position and keeps the watermark,
    the mail of pages 1 and 2 lands, and the result backs the loop off."""
    fake.history = [_limit_on(3, *_three_pages())]
    _serve(fake, "m1", "m1b", "m2", "m3")

    res = await cycle.run(_row(last_history_id="100"), from_loop=True)

    assert "error" not in res, res
    assert res.get("catch_up_incomplete") is True
    [phase_d] = cycle.phase_d()
    assert phase_d["history_id"] == "125"
    assert phase_d["keep_watermark"] is True
    assert phase_d["sync_note"] is None
    assert [m.provider_message_id for m in cycle.upserts] == ["m1", "m1b", "m2"]


@pytest.mark.parametrize("result", [
    SimpleNamespace(new_history_id=None),
    SimpleNamespace(new_history_id='{"v":1,"folders":{}}'),
    SimpleNamespace(new_history_id="7:9", rate_limited=False),
], ids=["outlook_no_cursor", "outlook_delta_cursor", "imap"])
def test_a_result_that_is_not_rate_limited_keeps_its_catch_up(result: Any) -> None:
    """Acceptance 8. Outlook never sets ``rate_limited``, IMAP sets it only
    when a sweep left new mail (EM-T6i), and a fake
    that does not subclass ``SyncResult`` has no such field. ``_next_cursor``
    gives them the same answer as before."""
    catch_up = sched._CatchUp(False, None, False)

    assert sched._next_cursor("acc-1", result, catch_up) == (
        result.new_history_id, catch_up)


def _log_writes(log: list[tuple[str, dict[str, Any]]]) -> list[Any]:
    """The ``provider_history_id`` of each sync-log write of phase (d)."""
    return [p["history_id"] for sql, p in log
            if "provider_history_id = :history_id" in sql]


async def test_the_sync_log_keeps_no_held_cursor(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """M27 (review round 1 F7). A held cycle writes the JSON cursor into the
    account row and NULL into the sync log, as the Outlook delta does. The
    next cycle moves on, and the sync log gets the plain history id."""
    fake.history = [_ok({"historyId": "120", "history": [_added("m1")]})]
    fake.message("m1", _refuse(503), _ok(_message("m1", "INBOX")))

    await cycle.run(_row(last_history_id="100"))
    held = cycle.phase_d()[0]["history_id"]
    await cycle.run(_row(last_history_id=held))

    assert json.loads(held)["held_cycles"] == 1
    assert [w["history_id"] for w in cycle.phase_d()] == [held, "120"]
    assert _log_writes(cycle.log) == [None, "120"]


async def test_six_short_loop_cycles_abandon_the_gap_and_write_the_fresh_seed(
        fake: _Gmail, cycle: SimpleNamespace,
        caplog: pytest.LogCaptureFixture) -> None:
    """M20 (E-B1, the open point of the audit, decided 2026-10-05). Each loop
    cycle gets the 404 and a sweep that stops at the page cap. The first
    five keep the stale cursor and the watermark. The sixth abandons the
    gap through the rule of the Outlook catch-up (``CATCH_UP_MAX_MISSES``):
    phase (d) writes the fresh seed and moves the watermark on."""
    fake.history = [_refuse(404, "notFound")]
    fake.profile = [_ok({"historyId": "900"})]

    def _endless(request: httpx.Request) -> httpx.Response:
        token = request.url.params.get("pageToken")
        n = int(token[1:]) if token else 1
        return httpx.Response(200, json={"messages": [], "nextPageToken": f"p{n + 1}"})

    fake.listing = _endless
    row = _row(last_history_id="100")

    with caplog.at_level(logging.WARNING, logger=SCHED_LOGGER):
        results = [await cycle.run(row, from_loop=True)
                   for _ in range(sched.CATCH_UP_MAX_MISSES)]

    writes = cycle.phase_d()
    assert [w["history_id"] for w in writes] == [None] * 5 + ["900"]
    assert [w["keep_watermark"] for w in writes] == [True] * 5 + [False]
    assert all(r.get("catch_up_incomplete") for r in results[:5])
    assert results[5].get("catch_up_abandoned") is True
    assert f"The catch-up of {GMAIL_RESET_SWEEP_NAME} stopped after" in (
        writes[5]["sync_note"])
    abandoned = [r.getMessage() for r in caplog.records
                 if r.getMessage().startswith("email.gmail_history_gap_abandoned")]
    assert abandoned == [
        f"email.gmail_history_gap_abandoned account=acc-1 "
        f"misses={sched.CATCH_UP_MAX_MISSES}"]


async def test_a_short_cycle_of_a_member_act_does_not_count(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Only a loop cycle counts toward the abandon, as for Outlook. Six
    manual syncs keep the stale cursor each time."""
    fake.history = [_refuse(404, "notFound")]
    fake.listing = _ok({"messages": [], "nextPageToken": "p2"})
    row = _row(last_history_id="100")

    for _ in range(sched.CATCH_UP_MAX_MISSES):
        await cycle.run(row)

    assert [w["history_id"] for w in cycle.phase_d()] == [None] * 6


# ── EM-G4b-f2: the first sweep goes on after a rate limit (§12.3.12.8) ──────


def _limit_label(refused: str, **ids: list[str]) -> Answer:
    """``_by_label``, with a 429 on each try of the list of *refused*."""
    answer = _by_label(**ids)

    def _answer(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("labelIds") == refused:
            return _refuse(429, "rateLimitExceeded")(request)
        return answer(request)
    return _answer


def _swept(fake: _Gmail) -> list[str]:
    """The label of each ``messages.list``, in order."""
    return [p["labelIds"][0] for p in fake.requests("/messages")]


WORK = canonical_folder("Work")
HOME = canonical_folder("Home")


async def test_the_first_sweep_reads_inbox_sent_and_draft_before_the_user_labels(
        fake: _Gmail) -> None:
    """Acceptance 1. The inbox fills first: INBOX, SENT and DRAFT, then each
    user label, then SPAM and TRASH."""
    fake.user_labels = [("Label_1", "Work")]
    fake.listing = _by_label()

    await _provider().sync_messages()

    assert _swept(fake) == ["INBOX", "SENT", "DRAFT", "Label_1", "SPAM", "TRASH"]


async def test_a_rate_limit_in_the_first_sweep_keeps_the_finished_labels(
        fake: _Gmail, caplog: pytest.LogCaptureFixture) -> None:
    """Acceptance 2. A rate limit on a user label keeps the mail of INBOX
    and SENT and sets ``rate_limited``. The cursor holds the seed and the
    labels left, from the label that the limit cut. The log line counts
    labels and names no message."""
    fake.user_labels = [("Label_1", "Work")]
    fake.listing = _limit_label("Label_1", INBOX=["m1"], SENT=["m2"])
    _serve(fake, "m1", "m2")

    with caplog.at_level(logging.WARNING, logger=LOGGER):
        result = await _provider().sync_messages()

    assert _ids(result) == ["m1", "m2"]
    assert result.messages_synced == 2
    assert result.rate_limited is True
    assert json.loads(result.new_history_id) == {
        "v": 1, "seed": "500",
        "sweep": [["Label_1", WORK], ["SPAM", None], ["TRASH", None]]}
    lines = [r.getMessage() for r in caplog.records
             if r.getMessage().startswith("gmail.sweep_partial")]
    assert lines == ["gmail.sweep_partial labels=3 left=3"]


def _refuse_label(label: str, status: int, **ids: list[str]) -> Answer:
    """``_by_label``, and *label* answers *status*."""
    plain = _by_label(**ids)

    def _answer(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("labelIds") == label:
            return httpx.Response(status, json={"error": {"message": "refused"}})
        return plain(request)
    return _answer


async def test_a_failed_label_is_read_again_and_is_no_good_sync(
        fake: _Gmail) -> None:
    """Task 6952. The sweep keeps the mail of the other labels. Its cursor
    names the inbox and the failed label, and the next sweep ends on the
    first seed."""
    fake.user_labels = [("Label_1", "Work")]
    fake.listing = _refuse_label("Label_1", 500, INBOX=["m1"], SPAM=["m2"])
    _serve(fake, "m1", "m2", "m3")

    result = await _provider().sync_messages()

    assert _ids(result) == ["m1", "m2"]
    assert result.catch_up_incomplete is True and result.rate_limited is False
    assert result.catch_up_folders == ["your Gmail labels"]
    assert result.reseed_history_id == "500"
    assert json.loads(result.new_history_id) == {
        "v": 1, "seed": "500", "sweep": [["INBOX", None], ["Label_1", WORK]]}

    fake.listing = _by_label(Label_1=["m3"])
    again = await _provider().sync_messages(history_id=result.new_history_id)
    assert _ids(again) == ["m3"] and again.new_history_id == "500"
    assert again.catch_up_incomplete is False


async def test_a_failed_label_before_a_rate_limit_stays_in_the_cursor(
        fake: _Gmail) -> None:
    limited = _limit_label("SPAM", INBOX=["m1"])
    refused = _refuse_label("SENT", 500)
    fake.listing = lambda request: (
        refused if request.url.params.get("labelIds") == "SENT" else limited
    )(request)
    _serve(fake, "m1")

    result = await _provider().sync_messages()

    assert result.rate_limited is True
    assert json.loads(result.new_history_id)["sweep"] == [
        ["SPAM", None], ["TRASH", None], ["SENT", None]]


@pytest.mark.parametrize("status", [400, 404])
async def test_a_label_that_is_gone_is_no_failure(
        fake: _Gmail, status: int) -> None:
    fake.user_labels = [("Label_1", "Work")]
    fake.listing = _refuse_label("Label_1", status, INBOX=["m1"])
    _serve(fake, "m1")

    result = await _provider().sync_messages()

    assert result.new_history_id == "500"
    assert result.catch_up_incomplete is False


async def test_a_failed_label_list_keeps_the_seed_and_asks_again(
        fake: _Gmail, monkeypatch: pytest.MonkeyPatch) -> None:
    """The cursor names the list, not a label. The next cycle asks for the
    list, reads the user label, and ends on the first seed."""
    async def _fails(_self: Any) -> Any:
        raise RuntimeError("no list")

    fake.user_labels = [("Label_1", "Work")]
    fake.listing = _by_label(INBOX=["m1"], Label_1=["m2"])
    _serve(fake, "m1", "m2")
    with monkeypatch.context() as mp:
        mp.setattr(GmailProvider, "list_folders", _fails)
        first = await _provider().sync_messages()
        assert _ids(first) == ["m1"] and first.catch_up_incomplete is True
        assert first.reseed_history_id == "500"
        assert json.loads(first.new_history_id) == {
            "v": 1, "seed": "500", "sweep": [["INBOX", None], ["*", None]]}
        held = await _provider().sync_messages(history_id=first.new_history_id)
        assert held.new_history_id == first.new_history_id
        assert held.catch_up_incomplete is True

    fake.profile = [_ok({"historyId": "900"})]
    last = await _provider().sync_messages(history_id=held.new_history_id)
    assert _ids(last) == ["m1", "m2"] and last.catch_up_incomplete is False
    assert last.new_history_id == "500", "the first seed is lost"
    assert "*" not in _swept(fake)


async def test_a_failed_inbox_comes_first_after_a_cut(fake: _Gmail) -> None:
    limited = _limit_label("SPAM", SENT=["m1"])
    refused = _refuse_label("INBOX", 500)
    fake.listing = lambda request: (
        refused if request.url.params.get("labelIds") == "INBOX" else limited
    )(request)
    _serve(fake, "m1")

    result = await _provider().sync_messages()

    assert json.loads(result.new_history_id)["sweep"] == [
        ["INBOX", None], ["SPAM", None], ["TRASH", None]]


@pytest.mark.parametrize("abandoned", [False, True])
def test_the_abandon_of_a_failed_label_takes_the_seed(abandoned: bool) -> None:
    """While the loop tries again, the cursor names the labels. The abandon
    takes the seed, so the history read goes on."""
    cut = gmail_mod._format_sweep("500", [("INBOX", None), ("Label_1", WORK)])
    result = SyncResult(new_history_id=cut, reseed_history_id="500",
                        catch_up_incomplete=True)
    outcome = sched._CatchUp(not abandoned, "a note", not abandoned)
    cursor, kept = sched._next_cursor("acc-1", result, outcome)
    assert cursor == ("500" if abandoned else cut) and kept == outcome


async def test_the_next_cycle_goes_on_from_the_label_that_the_limit_cut(
        fake: _Gmail) -> None:
    """Acceptance 3. The next cycle reads no seed, no label list and no
    history. It lists only the labels left, and returns the plain seed, so
    the cycle after it reads the history."""
    fake.listing = _by_label(Label_1=["m3"])
    _serve(fake, "m3")
    cursor = json.dumps({"v": 1, "seed": "500",
                         "sweep": [["Label_1", WORK], ["SPAM", None]]})

    result = await _provider().sync_messages(history_id=cursor)

    assert _swept(fake) == ["Label_1", "SPAM"]
    # The first request is the list of the cut label: no seed and no label
    # list. The fetch then warms the cache of label names, as each fetch does.
    assert fake.seen[0][1] == "/messages"
    assert fake.requests("/profile") == []
    assert fake.requests("/history") == []
    assert _ids(result) == ["m3"]
    assert result.new_history_id == "500"
    assert result.rate_limited is False


async def test_a_resumed_sweep_cut_again_keeps_its_seed(fake: _Gmail) -> None:
    """Acceptance 4. A second cut keeps the first seed, so the history after
    the sweep still reads each change made since the first cycle."""
    fake.listing = _limit_label("Label_2", Label_1=["m3"])
    _serve(fake, "m3")
    cursor = json.dumps({"v": 1, "seed": "500", "sweep": [
        ["Label_1", WORK], ["Label_2", HOME], ["TRASH", None]]})

    result = await _provider().sync_messages(history_id=cursor)

    assert _ids(result) == ["m3"]
    assert json.loads(result.new_history_id) == {
        "v": 1, "seed": "500", "sweep": [["Label_2", HOME], ["TRASH", None]]}


async def test_a_cut_sweep_after_a_failed_seed_keeps_the_mail_and_no_cursor(
        fake: _Gmail) -> None:
    """Acceptance 5. With no seed there is no cursor to keep. The mail of
    the finished labels still lands, and the next cycle seeds again."""
    fake.profile = [_refuse(500, "backendError")]
    fake.listing = _limit_label("SENT", INBOX=["m1"])
    _serve(fake, "m1")

    result = await _provider().sync_messages()

    assert _ids(result) == ["m1"]
    assert result.rate_limited is True
    assert result.new_history_id is None


@pytest.mark.parametrize("raw", [
    '{"v": 1, "seed": "x1", "sweep": []}', '{"v": 1, "seed": "5"}',
    '{"v": 1, "seed": "5", "sweep": 5}', '{"v": 1, "seed": "5", "sweep": [["a"]]}',
    '{"v": 1, "seed": "١٢", "sweep": []}', "[1]", '"text"', "500",
], ids=["seed_not_digits", "no_sweep", "sweep_not_a_list", "label_not_a_pair",
        "arabic_indic_seed", "json_list", "json_text", "history_id"])
def test_text_that_is_no_sweep_cursor(raw: str) -> None:
    """Acceptance 6. Text that is not the sweep form gives no resume. The
    sweep form is no history cursor, so an older process that meets it
    sweeps again from the start."""
    assert gmail_mod._parse_sweep(raw) is None
    form = gmail_mod._format_sweep("500", [("Label_1", WORK), ("SPAM", None)])
    assert gmail_mod._parse_sweep(form) == ("500", [("Label_1", WORK), ("SPAM", None)])
    assert gmail_mod._parse_cursor(form) is None


async def test_the_give_up_line_names_the_reason_and_the_message_of_google(
        fake: _Gmail, caplog: pytest.LogCaptureFixture) -> None:
    """Acceptance 7. The log line of a spent rate limit carries the reason
    and the message of Google, so the next reader knows which limit it was."""
    fake.listing = _limit_label("INBOX")

    with caplog.at_level(logging.WARNING, logger=LOGGER), \
            pytest.raises(GmailRateLimited):
        await _provider().sync_messages()

    [line] = [r.getMessage() for r in caplog.records
              if r.getMessage().startswith("gmail.rate_limit_gave_up")]
    assert line.endswith("reason=rateLimitExceeded message='refused'"), line


async def test_a_cut_first_sweep_writes_its_mail_and_the_sweep_cursor(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Acceptance 8, hermetic. The cut cycle is no error: phase (d) writes
    the mail and the sweep cursor, and the loop backs off. The next cycle
    reads the stored cursor, finishes the sweep and writes the plain seed.
    The sync log gets NULL for the sweep cursor, as for a held cursor."""
    fake.user_labels = [("Label_1", "Work")]
    refused = {"on": True}
    cut = _limit_label("Label_1", INBOX=["m1"], Label_1=["m3"])
    whole = _by_label(INBOX=["m1"], Label_1=["m3"])
    fake.listing = lambda request: (cut if refused["on"] else whole)(request)
    _serve(fake, "m1", "m3")

    first = await cycle.run(_row(), from_loop=True)
    stored = cycle.phase_d()[0]["history_id"]
    refused["on"] = False
    second = await cycle.run(_row(last_history_id=stored), from_loop=True)

    assert "error" not in first, first
    assert first.get("catch_up_incomplete") is True
    assert first.get("resume_soon") is True
    assert json.loads(stored)["seed"] == "500"
    assert "error" not in second and "catch_up_incomplete" not in second, second
    assert [w["history_id"] for w in cycle.phase_d()] == [stored, "500"]
    assert _log_writes(cycle.log) == [None, "500"]
    assert [m.provider_message_id for m in cycle.upserts] == ["m1", "m3"]


async def test_a_rate_limit_on_the_first_label_writes_no_cursor(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Acceptance 9. A rate limit before a finished label stops the cycle,
    as a rate limit on the first history page does (D-G4b-f1-3)."""
    fake.listing = _limit_label("INBOX")

    res = await cycle.run(_row(), from_loop=True)

    assert res == {"synced": 0, "resume_soon": True}
    assert cycle.phase_d() == []


# ── EM-G4b-f3: a cycle stops early, and the next one goes on (§12.3.12.9) ───


def _shows_no_error(cycle: SimpleNamespace) -> bool:
    """True when the cycle wrote no ``error`` status to the account, and it
    ended ``idle``. The banner of the Email app reads that status."""
    sqls = [sql for sql, _ in cycle.log if "UPDATE email_accounts" in sql]
    return (not any("sync_status = 'error'" in sql for sql in sqls)
            and any("sync_status = 'idle'" in sql for sql in sqls))


def _import_pages(*pages: list[str]) -> Answer:
    """``messages.list`` of the import, with one page of ids for each token."""
    def _answer(request: httpx.Request) -> httpx.Response:
        token = request.url.params.get("pageToken")
        index = int(token) if token else 0
        body: dict[str, Any] = {"messages": [{"id": i} for i in pages[index]]}
        if index + 1 < len(pages):
            body["nextPageToken"] = str(index + 1)
        return httpx.Response(200, json=body)
    return _answer


REFUSED = _refuse(429, "rateLimitExceeded")
FIRST_IMPORT = {"initial_sync_done": False, "last_synced_at": None}


def _import_done(cycle: SimpleNamespace) -> bool:
    return any("import_phase = 'done'" in sql for sql, _ in cycle.log)


async def test_a_cycle_paces_its_calls_and_a_bare_provider_does_not(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """A cycle of the scheduler names the mailbox, so its calls wait on the
    meter. A provider that a member's call builds names none (acceptance 3)."""
    await cycle.run(_row(last_history_id="100"))

    assert cycle.providers[0].quota_mailbox == "acc-1"
    assert _provider().quota_mailbox is None


async def test_a_rate_limit_in_a_first_import_shows_no_error_while_it_reads(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Acceptance 5. This is the case of account 3c8bbcad: the page that a
    limit cut is lost, and the finished page stays. The cycle shows no error,
    the import stays open, and the watermark stays NULL."""
    fake.listing = _import_pages(["m1"], ["m2"])
    _serve(fake, "m1")
    fake.message("m2", REFUSED)

    res = await cycle.run(_row(**FIRST_IMPORT), from_loop=True)

    assert "error" not in res, res
    assert res["resume_soon"] is True
    assert [m.provider_message_id for m in cycle.upserts] == ["m1"]
    assert _shows_no_error(cycle)
    assert not _import_done(cycle)
    assert [p["keep_watermark"] for p in cycle.phase_d()] == [True]


async def test_an_import_stops_after_its_share_of_a_cycle(
        fake: _Gmail, cycle: SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture) -> None:
    """Acceptance 4. The import gives the mailbox lock back after
    ``IMPORT_CYCLE_MAILS``, so a member act waits less than
    ``SYNC_LOCK_WAIT_SECS``. The recurring sweep still runs, the import stays
    open, and the next cycle comes soon."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 2)
    fake.listing = _import_pages(["m1", "m2"], ["m3"])
    _serve(fake, "m1", "m2")

    with caplog.at_level(logging.INFO, logger=SCHED_LOGGER):
        res = await cycle.run(_row(**FIRST_IMPORT), from_loop=True)

    assert res["resume_soon"] is True
    assert "error" not in res, res
    assert fake.requests("/messages/m3") == []
    assert fake.requests("/history"), "the sweep did not run"
    assert not _import_done(cycle)
    assert [p["keep_watermark"] for p in cycle.phase_d()] == [True]
    assert "sync.import_paused account=acc-1 read=2" in [
        r.getMessage() for r in caplog.records]


async def test_the_worst_cycle_is_shorter_than_the_lock_wait() -> None:
    """Acceptance 4. The share is checked after a batch, so an import reads
    99 mails past it at most. The sweep then reads one page, and the body
    backfill reads its batch. That takes less time than a member act waits
    for the mailbox lock."""
    per_read = 60 * 60 / gmail_mod.GMAIL_PACED_UNITS_PER_MINUTE
    worst = (GmailProvider.IMPORT_CYCLE_MAILS + sched.IMPORT_BATCH_SIZE - 1
             + sched.IMPORT_BATCH_SIZE + body_backfill.DEFAULT_BATCH)
    assert worst * per_read < sched.SYNC_LOCK_WAIT_SECS


async def test_a_cycle_keys_the_meter_like_the_mailbox_lock(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Acceptance 2. The manual sync takes the id from the request, so two
    forms of one UUID can meet. They are one mailbox and one meter."""
    raw = "A1B2C3D4-0000-4000-8000-00000000AB12"

    await cycle.run(_row(last_history_id="100"), account=raw)

    assert cycle.providers[0].quota_mailbox == raw.lower()


async def test_the_meter_outlives_a_cycle(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Acceptance 2. The mailbox lock goes after each cycle. The meter stays,
    because the quota of Google spans cycles."""
    await cycle.run(_row(last_history_id="100"))

    assert "acc-1" in gmail_mod._gmail_next_slot


async def test_a_disconnect_forgets_the_meter_and_the_clock(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance 2. A mailbox that left keeps no entry."""
    raw = "A1B2C3D4-0000-4000-8000-00000000AB12"
    monkeypatch.setattr(gmail_mod, "_gmail_next_slot", {raw.lower(): 1.0})
    monkeypatch.setattr(sched, "_rate_limit_since", {raw.lower(): 1.0})

    await sched.remove_account_sync(raw)

    assert gmail_mod._gmail_next_slot == {}
    assert sched._rate_limit_since == {}


async def test_the_sweep_after_a_spent_share_reads_one_page(
        fake: _Gmail, cycle: SimpleNamespace,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance 4. The import spent the share. The sweep still reads its
    first page, because a long import must not stop new mail (owner answer
    Q2). Then the cycle ends, and the cursor holds the finished page."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 2)
    fake.listing = _import_pages(["a1", "a2"], ["a3"])
    fake.history = [_pages(*_three_pages())]
    _serve(fake, "a1", "a2", "m1", "m1b")

    res = await cycle.run(_row(last_history_id="100", **FIRST_IMPORT),
                          from_loop=True)

    assert "error" not in res, res
    assert res["resume_soon"] is True
    assert len(fake.requests("/history")) == 1
    assert fake.requests("/messages/m2") == []
    assert sorted(m.provider_message_id for m in cycle.upserts) == [
        "a1", "a2", "m1", "m1b"]
    assert [p["history_id"] for p in cycle.phase_d()] == ["107"]


async def test_a_rerun_waits_for_the_next_cycle_after_an_early_stop(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance 4. The next cycle comes soon, so a rerun would only hold
    the mailbox lock for a second share."""
    reruns: list[str] = []

    async def _cycle(account_id: str, **_k: Any) -> dict[str, Any]:
        reruns.append(account_id)
        return {"synced": 0}

    monkeypatch.setattr(sched, "_sync_cycle", _cycle)
    monkeypatch.setattr(sched, "_sync_rerun", {"acc-1"})
    stopped = {"synced": 100, "resume_soon": True}

    assert await sched._rerun_once("acc-1", "acc-1", ORG, stopped) == stopped
    assert reruns == []


def _stale_history(fake: _Gmail) -> None:
    fake.history = [_refuse(404)]


def _old_or_new(new: Answer, old: Answer) -> Answer:
    """The list of a reset sweep: *old* for a read that resumes."""
    def _answer(request: httpx.Request) -> httpx.Response:
        resumes = "before:" in request.url.params.get("q", "")
        return (old if resumes else new)(request)
    return _answer


def _dated_mail(fake: _Gmail, **hours_ago: float) -> dict[str, dict[str, Any]]:
    """Serve each mail of *hours_ago*, and return each message by id."""
    mails = {mid: _message(mid, "INBOX", hours_ago=age)
             for mid, age in hours_ago.items()}
    for mid, mail in mails.items():
        fake.message(mid, _ok(mail))
    return mails


def _second(mail: dict[str, Any]) -> int:
    return int(mail["internalDate"]) // 1000


def _dated_list(mails: dict[str, dict[str, Any]], size: int) -> Answer:
    """``messages.list`` as Gmail answers a reset sweep: newest first, in
    pages of *size*, and with ``after:`` and ``before:`` applied."""
    def _answer(request: httpx.Request) -> httpx.Response:
        terms = dict(term.split(":") for term in
                     request.url.params.get("q", "").split())
        low, high = int(terms.get("after", 0)), int(terms.get("before", 10 ** 12))
        ids = [mid for mid, mail in sorted(
            mails.items(), key=lambda item: -_second(item[1]))
            if low < _second(mail) < high]
        offset = int(request.url.params.get("pageToken") or 0)
        body: dict[str, Any] = {
            "messages": [{"id": mid} for mid in ids[offset:offset + size]]}
        if offset + size < len(ids):
            body["nextPageToken"] = str(offset + size)
        return httpx.Response(200, json=body)
    return _answer


async def test_a_reset_sweep_stops_at_its_share_and_goes_on(
        fake: _Gmail, cycle: SimpleNamespace,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance 9. Before this slice a reset sweep held the lock for its
    whole read. It now stops after its share, with the oldest mail that it
    read as the bound. The next cycle reads no seed and no history, and it
    reads that second again and goes on. The end writes the seed of the
    first cycle, so the history read gets each change made during the
    sweep."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 2)
    _stale_history(fake)
    mails = _dated_mail(fake, m1=1, m2=2, m3=3)
    fake.listing = _dated_list(mails, size=2)

    first = await cycle.run(_row(last_history_id="100"), from_loop=True)
    stored = cycle.phase_d()[0]["history_id"]
    second = await cycle.run(_row(last_history_id=stored), from_loop=True)

    point = json.loads(stored)
    bound = _second(mails["m2"])
    assert first["resume_soon"] is True
    assert "error" not in first and "catch_up_incomplete" in first, first
    assert point["seed"] == "500"
    assert point["reset"][1] == bound
    assert [p["q"][0] for p in fake.requests("/messages")] == [
        f"after:{point['reset'][0]}",
        f"after:{point['reset'][0]} before:{bound + 1}"]
    assert [p["keep_watermark"] for p in cycle.phase_d()] == [True, False]
    assert "error" not in second and "resume_soon" not in second, second
    assert [p["history_id"] for p in cycle.phase_d()] == [stored, "500"]
    assert len(fake.requests("/profile")) == 1
    assert len(fake.requests("/history")) == 1
    assert [m.provider_message_id for m in cycle.upserts] == [
        "m1", "m2", "m2", "m3"]


async def test_a_failed_fetch_does_not_lift_the_share(
        fake: _Gmail, monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance 9. One 503 used to lift the share for the whole sweep, so
    the sweep read 15 of 16 mails under the mailbox lock. It now stops after
    its page."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 2)
    _stale_history(fake)
    ids = [f"m{index}" for index in range(16)]
    fake.listing = _import_pages(*[ids[at:at + 2] for at in range(0, 16, 2)])
    _serve(fake, *ids)
    fake.message("m0", _refuse(503, "backendError"))

    result = await _provider().sync_messages(history_id="100")

    assert len(fake.requests("/messages")) == 1
    assert _ids(result) == ["m1"]
    # EM-G4b-f4: the failed mail at the top holds the bound, and the cycle
    # counts in ``held``. Before it the sweep counted as short.
    assert result.rate_limited is True
    assert json.loads(result.new_history_id) == {
        "held": 1, "reset": [None, None], "seed": "500", "v": 1}


async def test_the_cut_bound_stays_above_a_failed_fetch(
        fake: _Gmail, cycle: SimpleNamespace,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance 9. ``m2`` fails, and ``m3`` is older and read. The bound
    stays at ``m1``, so the next cycle lists ``m2`` again and reads it."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 3)
    _stale_history(fake)
    mails = _dated_mail(fake, m1=1, m2=2, m3=3, m4=4)
    fake.message("m2", _refuse(503, "backendError"), _ok(mails["m2"]))
    fake.listing = _dated_list(mails, size=3)

    await cycle.run(_row(last_history_id="100"), from_loop=True)
    stored = cycle.phase_d()[-1]["history_id"]
    await cycle.run(_row(last_history_id=stored), from_loop=True)
    moved = cycle.phase_d()[-1]["history_id"]
    await cycle.run(_row(last_history_id=moved), from_loop=True)

    assert json.loads(stored)["reset"][1] == _second(mails["m1"])
    assert json.loads(moved)["reset"][1] == _second(mails["m3"])
    assert cycle.phase_d()[-1]["history_id"] == "500"
    assert {m.provider_message_id for m in cycle.upserts} == {
        "m1", "m2", "m3", "m4"}


async def test_the_bound_stays_above_the_first_failed_fetch(
        fake: _Gmail, monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance 9. A second failed fetch cannot move the hold past the
    first one."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 4)
    _stale_history(fake)
    mails = _dated_mail(fake, m1=1, m2=2, m3=3, m4=4, m5=5)
    fake.message("m2", _refuse(503, "backendError"))
    fake.message("m4", _refuse(503, "backendError"))
    fake.listing = _dated_list(mails, size=2)

    result = await _provider().sync_messages(history_id="100")

    assert result.rate_limited is True
    assert json.loads(result.new_history_id)["reset"][1] == _second(mails["m1"])


async def test_a_limit_keeps_the_bound_above_a_failed_fetch(
        fake: _Gmail) -> None:
    """Acceptance 9. A rate limit after a page with a failed fetch keeps the
    finished pages, and the bound stays above the failed mail."""
    _stale_history(fake)
    mails = _dated_mail(fake, m1=1, m2=2, m3=3, m4=4, m5=5)
    fake.message("m2", _refuse(503, "backendError"))
    fake.message("m5", REFUSED)
    fake.listing = _dated_list(mails, size=3)

    result = await _provider().sync_messages(history_id="100")

    assert result.rate_limited is True
    assert _ids(result) == ["m1", "m3"]
    assert json.loads(result.new_history_id)["reset"][1] == _second(mails["m1"])


async def test_a_mail_that_fails_for_good_cannot_stop_the_reset_sweep(
        fake: _Gmail, cycle: SimpleNamespace,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture) -> None:
    """EM-G4b-f4 (task 1448). The newest mail fails in each cycle, so the
    bound cannot move. Two cycles hold it, with the count in ``held``. The
    third moves the bound past the failed mail and logs
    ``gmail.fetch_abandoned``. The fourth reads the older mail ``m3`` and
    ends with the seed. Before EM-G4b-f4 the abandon after
    ``CATCH_UP_MAX_MISSES`` wrote the seed, and ``m3`` stayed unread."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 2)
    _stale_history(fake)
    mails = _dated_mail(fake, m1=1, m2=2, m3=3)
    fake.message("m1", _refuse(503, "backendError"))
    fake.listing = _dated_list(mails, size=2)

    stored = "100"
    for _ in range(gmail_mod.GMAIL_FETCH_HOLD_CYCLES + 1):
        await cycle.run(_row(last_history_id=stored), from_loop=True)
        stored = cycle.phase_d()[-1]["history_id"]

    written = [p["history_id"] for p in cycle.phase_d()]
    assert [json.loads(w).get("held") for w in written[:2]] == [1, 2]
    assert [json.loads(w)["reset"][1] for w in written[:2]] == [None, None]
    after = json.loads(written[0])["reset"][0]
    assert json.loads(written[2]) == {
        "reset": [after, _second(mails["m2"])], "seed": "500", "v": 1}
    assert written[3] == "500"
    assert "m3" in {m.provider_message_id for m in cycle.upserts}
    assert "m1" not in {m.provider_message_id for m in cycle.upserts}
    abandoned = [r.getMessage() for r in caplog.records
                 if "gmail.fetch_abandoned" in r.getMessage()]
    assert abandoned == ["gmail.fetch_abandoned message_id=m1 held_cycles=3"]
    assert len(fake.requests("/profile")) == 1


async def test_a_held_reset_bound_records_the_abandoned_mail(
        fake: _Gmail, monkeypatch: pytest.MonkeyPatch) -> None:
    """EM-G4b-f4. The cycle that moves past a failed mail records it in
    ``errors`` with its id only, as the history path does. A held cycle
    before the cap records no abandon."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 2)
    _stale_history(fake)
    mails = _dated_mail(fake, m1=1, m2=2, m3=3)
    fake.message("m1", _refuse(503, "backendError"))
    fake.listing = _dated_list(mails, size=2)
    held = gmail_mod._format_reset(
        "500", None, None, gmail_mod.GMAIL_FETCH_HOLD_CYCLES - 2)
    last = gmail_mod._format_reset(
        "500", None, None, gmail_mod.GMAIL_FETCH_HOLD_CYCLES - 1)

    before = await _provider().sync_messages(history_id=held)
    at_cap = await _provider().sync_messages(history_id=last)

    assert not any("fetch_abandoned" in e for e in before.errors)
    assert json.loads(before.new_history_id)["held"] == (
        gmail_mod.GMAIL_FETCH_HOLD_CYCLES - 1)
    cycles = gmail_mod.GMAIL_FETCH_HOLD_CYCLES
    assert f"gmail.fetch_abandoned id=m1 held_cycles={cycles}" in at_cap.errors
    assert json.loads(at_cap.new_history_id)["reset"][1] == _second(mails["m2"])
    assert "held" not in json.loads(at_cap.new_history_id)


async def test_the_cap_records_only_the_failed_mail_that_it_passes(
        fake: _Gmail, monkeypatch: pytest.MonkeyPatch) -> None:
    """EM-G4b-f4, verifier finding. ``m1`` fails at the top, and ``m3``
    fails at the bottom of the read. At the cap the bound moves to ``m2``,
    the oldest mail that came. ``m3`` is older than that bound, so the next
    cycle lists it again, and it gets no abandon record."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 3)
    _stale_history(fake)
    mails = _dated_mail(fake, m1=1, m2=2, m3=3, m4=4, m5=5)
    fake.message("m1", _refuse(503, "backendError"))
    fake.message("m3", _refuse(503, "backendError"))
    fake.listing = _dated_list(mails, size=3)
    last = gmail_mod._format_reset(
        "500", None, None, gmail_mod.GMAIL_FETCH_HOLD_CYCLES - 1)

    result = await _provider().sync_messages(history_id=last)

    abandoned = [e for e in result.errors if "fetch_abandoned" in e]
    cycles = gmail_mod.GMAIL_FETCH_HOLD_CYCLES
    assert abandoned == [f"gmail.fetch_abandoned id=m1 held_cycles={cycles}"]
    assert json.loads(result.new_history_id)["reset"][1] == _second(mails["m2"])


async def test_a_bound_that_moves_clears_the_held_count(
        fake: _Gmail, monkeypatch: pytest.MonkeyPatch) -> None:
    """EM-G4b-f4. The count belongs to the bound. A cycle whose failed mail
    is below mail that it read moves the bound above the failed mail, and
    the count goes back to 0. So a failed mail never holds the sweep for
    more than ``GMAIL_FETCH_HOLD_CYCLES`` cycles in a row."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 3)
    _stale_history(fake)
    mails = _dated_mail(fake, m1=1, m2=2, m3=3, m4=4)
    fake.message("m2", _refuse(503, "backendError"))
    fake.listing = _dated_list(mails, size=3)
    held = gmail_mod._format_reset("500", None, None, 2)

    result = await _provider().sync_messages(history_id=held)

    point = json.loads(result.new_history_id)
    assert point["reset"][1] == _second(mails["m1"])
    assert "held" not in point
    assert not any("fetch_abandoned" in e for e in result.errors)


async def test_a_reset_sweep_with_no_seed_reads_on(
        fake: _Gmail, monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance 9. A cursor cannot hold the point with no seed."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 1)
    _stale_history(fake)
    fake.profile = [_refuse(500)]
    fake.listing = _import_pages(["m1"], ["m2"])
    _serve(fake, "m1", "m2")

    result = await _provider().sync_messages(history_id="100")

    assert result.rate_limited is False
    assert result.catch_up_incomplete is True
    assert _ids(result) == ["m1", "m2"]


async def test_a_limit_keeps_the_finished_pages_of_a_reset_sweep(
        fake: _Gmail) -> None:
    """Acceptance 9. The page that the limit cut reads again in the next
    cycle. A limit on the first page still raises."""
    _stale_history(fake)
    fake.listing = _import_pages(["m1"], ["m2", "m2b"])
    _serve(fake, "m1", "m2")
    fake.message("m2b", REFUSED)

    result = await _provider().sync_messages(history_id="100")

    assert result.rate_limited is True
    assert _ids(result) == ["m1"]
    assert json.loads(result.new_history_id)["seed"] == "500"


async def test_a_limit_on_the_first_reset_page_raises(fake: _Gmail) -> None:
    """Acceptance 9. No page finished, so the sweep has nothing to keep."""
    _stale_history(fake)
    fake.listing = _import_pages(["m1"], ["m2"])
    fake.message("m1", REFUSED)

    with pytest.raises(GmailRateLimited):
        await _provider().sync_messages(history_id="100")


async def test_a_reset_sweep_that_cannot_move_counts_as_short(
        fake: _Gmail, monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance 9. A page whose mail all has one second cannot move the
    bound. The sweep then counts as short, so the scheduler abandons it
    after its tries, and no cycle reads the same page for ever."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 1)
    message = _message("m1", "INBOX")
    second = int(message["internalDate"]) // 1000
    fake.listing = _import_pages(["m1"], ["m2"])
    fake.message("m1", _ok(message))
    stored = gmail_mod._format_reset(
        "500", None, datetime.fromtimestamp(second, UTC))

    result = await _provider().sync_messages(history_id=stored)

    assert result.rate_limited is False
    assert result.catch_up_incomplete is True
    assert result.new_history_id is None


@pytest.mark.parametrize("form", [
    "123",
    '{"v":1,"seed":"abc","reset":[null,null]}',
    '{"v":1,"seed":"5"}',
    '{"v":1,"seed":"5","reset":[1]}',
    '{"v":1,"seed":"5","reset":"xy"}',
    '{"v":1,"seed":"5","reset":["a",null]}',
    '{"v":1,"seed":"5","reset":[null,null],"held":"x"}',
    "not json",
])
def test_text_that_is_no_reset_cursor(form: str) -> None:
    assert gmail_mod._parse_reset(form) is None


@pytest.mark.parametrize("held", [0, 2])
def test_a_reset_cursor_is_no_other_cursor(held: int) -> None:
    """An older process reads it as no cursor, and sweeps from the start."""
    form = gmail_mod._format_reset("500", None, datetime.now(UTC), held)

    assert gmail_mod._parse_cursor(form) is None
    assert gmail_mod._parse_sweep(form) is None
    assert sched._log_cursor(form) is None
    assert gmail_mod._parse_reset(form)[0] == "500"
    assert gmail_mod._parse_reset(form)[3] == held
    assert ("held" in json.loads(form)) is (held > 0)


async def test_a_deep_sync_keeps_its_error_when_the_sweep_raises(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Acceptance 6. A download job reads the result. A soft result would
    let Process past run over a range that it did not download."""
    fake.listing = _import_pages(["m1"])
    _serve(fake, "m1")
    fake.history = [REFUSED]

    res = await cycle.run(_row(last_history_id="100"), deep=True)

    assert sched.download_failure(res) is not None
    assert "resume_soon" not in res
    assert any("sync_status = 'error'" in sql for sql, _ in cycle.log)


async def test_a_partial_sweep_keeps_a_real_import_error(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Acceptance 5. Only an import error that IS the rate limit goes away."""
    fake.listing = _refuse(500)
    fake.history = [_limit_on(2, *_three_pages())]
    _serve(fake, "m1", "m1b")

    res = await cycle.run(_row(last_history_id="100", **FIRST_IMPORT),
                          from_loop=True)

    assert "500" in res["error"]
    assert "resume_soon" not in res
    assert any("sync_status = 'error'" in sql for sql, _ in cycle.log)


async def test_a_raised_limit_keeps_a_real_import_error(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Acceptance 5. The same rule when the sweep raises."""
    fake.listing = _refuse(500)
    fake.history = [REFUSED]

    res = await cycle.run(_row(last_history_id="100", **FIRST_IMPORT),
                          from_loop=True)

    assert "error" in res, res
    assert "resume_soon" not in res


async def test_a_deep_sync_reads_past_the_share_and_keeps_its_error(
        fake: _Gmail, cycle: SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Acceptance 6. A deep sync of a member act has no resume point. It
    reads past the share, and a rate limit keeps its error."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 1)
    fake.listing = _import_pages(["m1"], ["m2"], ["m3"])
    _serve(fake, "m1", "m2")
    fake.message("m3", REFUSED)

    res = await cycle.run(_row(last_history_id="100"), deep=True)

    assert "Gmail rate limit" in res["error"]
    assert "resume_soon" not in res
    assert [m.provider_message_id for m in cycle.upserts] == ["m1", "m2"]
    assert any("sync_status = 'error'" in sql for sql, _ in cycle.log)


def _age_the_refusal() -> None:
    """Move the first refusal of ``acc-1`` back past the soft time."""
    sched._rate_limit_since[sched._lock_key("acc-1")] -= sched.RATE_LIMIT_SOFT_SECS


async def test_clicks_of_sync_now_cannot_bring_the_error_forward(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Acceptance 7. The rule counts time, so twelve fast cycles stay soft."""
    fake.history = [REFUSED]

    runs = [await cycle.run(_row(last_history_id="100")) for _ in range(12)]

    assert all(r == {"synced": 0, "resume_soon": True} for r in runs)
    assert _shows_no_error(cycle)


async def test_a_refusal_shows_the_error_after_the_soft_time(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Acceptance 7. A long refusal cannot stay out of sight: each cycle
    after the soft time is a failure, so the loop backs off."""
    fake.history = [REFUSED]

    await cycle.run(_row(last_history_id="100"))
    _age_the_refusal()
    last = await cycle.run(_row(last_history_id="100"))
    after = await cycle.run(_row(last_history_id="100"))

    assert "error" in last and "error" in after
    assert any("sync_status = 'error'" in sql for sql, _ in cycle.log)


async def test_a_refusal_with_no_exception_writes_the_error(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Acceptance 7. A sweep with no seed keeps its mail and stores no
    cursor, so it reads the same INBOX in each cycle. That is no progress:
    the result route shows the error too, and does not back off in silence."""
    fake.profile = [_refuse(500)]
    fake.listing = _limit_label("SENT", INBOX=["m1"])
    _serve(fake, "m1")

    first = await cycle.run(_row(), from_loop=True)
    _age_the_refusal()
    last = await cycle.run(_row(), from_loop=True)

    assert first.get("resume_soon") is True and "error" not in first, first
    assert last["error"] == sched._RATE_LIMIT_ERROR
    assert "resume_soon" not in last
    assert any("sync_status = 'error'" in sql for sql, _ in cycle.log)


@pytest.mark.parametrize("partial", [False, True])
async def test_a_cycle_that_moves_clears_the_clock(
        fake: _Gmail, cycle: SimpleNamespace, partial: bool) -> None:
    """Acceptance 7. A clean cycle clears the clock. So does a cycle that a
    limit cut after its cursor moved."""
    sched._rate_limit_since[sched._lock_key("acc-1")] = 0.0
    if partial:
        fake.history = [_limit_on(2, *_three_pages())]
        _serve(fake, "m1", "m1b")
    else:
        fake.history = [_ok({"historyId": "510"})]

    res = await cycle.run(_row(last_history_id="100"))

    assert "error" not in res, res
    assert res.get("resume_soon") is (True if partial else None)
    assert sched._rate_limit_since == {}


async def test_an_unchanged_cursor_is_no_progress(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Acceptance 7. A limit cut the read after an empty page, so the cursor
    did not move. That starts the clock, and it does not clear it."""
    empty = {"historyId": MAILBOX_ID, "history": []}
    fake.history = [_limit_on(2, empty, empty)]

    res = await cycle.run(_row(last_history_id="100"))

    assert cycle.phase_d()[-1]["history_id"] == "100"
    assert res["resume_soon"] is True
    assert sched._lock_key("acc-1") in sched._rate_limit_since


async def test_a_limit_after_the_import_wrote_mail_clears_the_clock(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """Acceptance 7. The import wrote mail, and the sweep of the same cycle
    raised. The mailbox moved, so the clock clears."""
    sched._rate_limit_since[sched._lock_key("acc-1")] = 0.0
    fake.listing = _import_pages(["m1"])
    _serve(fake, "m1")
    fake.history = [REFUSED]

    res = await cycle.run(_row(**FIRST_IMPORT), from_loop=True)

    assert res == {"synced": 1, "resume_soon": True}
    assert sched._rate_limit_since == {}
    assert _shows_no_error(cycle)


def _stored_cursor(cycle: SimpleNamespace) -> Any:
    """The value that the cycles left in ``last_history_id``."""
    written = [p["history_id"] if "history_id" in p else p["seed"]
               for sql, p in cycle.log
               if "last_history_id" in sql and ("history_id" in p or "seed" in p)]
    return written[-1] if written else None


async def test_a_seed_survives_a_sweep_that_raises(
        fake: _Gmail, cycle: SimpleNamespace) -> None:
    """The seed goes to the row before the import reads. Else a sweep that
    raises on page 1 loses it, the next cycle seeds a later value, and mail
    that arrived between the two seeds is read by neither the import nor the
    history."""
    fake.profile = [_ok({"historyId": "500"}), _ok({"historyId": "600"})]
    fake.listing = _import_pages(["m1"], ["m2"])
    _serve(fake, "m1")
    fake.message("m2", REFUSED)
    fake.history = [REFUSED]

    await cycle.run(_row(**FIRST_IMPORT), from_loop=True)
    stored = _stored_cursor(cycle)
    fake.history = [_ok({"historyId": "610"})]
    await cycle.run(_row(**FIRST_IMPORT, last_history_id=stored), from_loop=True)

    assert stored == "500"
    assert fake.requests("/history")[-1]["startHistoryId"] == ["500"]


def _loop_sleeps(monkeypatch: pytest.MonkeyPatch,
                 results: list[dict[str, Any]]) -> Callable[[], Any]:
    """Run the loop over *results*, and return the sleep after each one."""
    class _Stop(BaseException):
        pass

    sleeps: list[float] = []
    queue = list(results)

    async def _sync(account_id: str, **_kw: Any) -> dict[str, Any]:
        return queue.pop(0)

    async def _sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if not queue:
            raise _Stop

    async def _hook(*_a: Any, **_k: Any) -> None:
        return None

    async def _interval(*_a: Any) -> int:
        return 300

    monkeypatch.setattr(sched, "_sync_account", _sync)
    monkeypatch.setattr(sched, "run_hook", _hook)
    monkeypatch.setattr(sched, "_get_account_sync_interval", _interval)
    monkeypatch.setattr(sched, "_auth_wait_left", _no_auth_wait)
    monkeypatch.setattr(sched.asyncio, "sleep", _sleep)

    async def _run() -> list[float]:
        with pytest.raises(_Stop):
            await sched._account_sync_loop("acc-1", 300, organization_id=ORG)
        return sleeps
    return _run


async def test_the_loop_comes_back_soon_after_an_early_stop(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance 8. Before this fix a limit doubled the sleep to the cap of
    an hour, and an import of a large mailbox took days. The doubling stays
    for a real failure, and an early stop resets it."""
    soon = sched.SYNC_RESUME_SECS
    run = _loop_sleeps(monkeypatch, [
        {"synced": 100, "resume_soon": True},
        {"synced": 3, "resume_soon": True, "catch_up_incomplete": True},
        {"error": "refused"},
        {"error": "refused"},
        {"synced": 0, "resume_soon": True},
        {"synced": 0},
    ])

    assert await run() == [soon, soon, 600, 1200, soon, 300]


async def test_a_first_sweep_gives_the_lock_back_after_its_share(
        fake: _Gmail, monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance 4. The sweep stops at a label after its share, and the
    cursor holds the labels left. Each label read so far stays."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 2)
    fake.listing = _by_label(INBOX=["m1", "m2"], SENT=["m3"])
    _serve(fake, "m1", "m2", "m3")

    result = await _provider().sync_messages(history_id=None)

    assert _swept(fake) == ["INBOX"]
    assert _ids(result) == ["m1", "m2"]
    assert result.rate_limited is True
    assert json.loads(result.new_history_id)["sweep"][0] == ["SENT", None]


async def test_a_first_sweep_with_no_seed_reads_past_its_share(
        fake: _Gmail, monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance 4. A cursor cannot hold the labels left with no seed, so a
    stop would read the same labels in each cycle."""
    monkeypatch.setattr(GmailProvider, "IMPORT_CYCLE_MAILS", 1)
    fake.profile = [_refuse(500)]
    fake.listing = _by_label(INBOX=["m1"], SENT=["m2"])
    _serve(fake, "m1", "m2")

    result = await _provider().sync_messages(history_id=None)

    assert result.rate_limited is False
    assert _ids(result) == ["m1", "m2"]


# ── R8: the cursor on a real database ───────────────────────────────────────


def _dsn(p: Any) -> str:
    return p.app_url.render_as_string(hide_password=False)


def _gmail_account(admin: Any, org: str, provider: str = "gmail") -> str:
    with admin.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, sync_enabled, sync_interval_secs, "
            "sync_status, organization_id) "
            "VALUES (:u, :p, :m, 'x', true, 300, 'idle', CAST(:o AS uuid)) "
            "RETURNING id"),
            {"u": f"g4b-{uuid.uuid4().hex[:8]}@em-g4b.test", "p": provider,
             "m": f"box-{uuid.uuid4().hex[:8]}@em-g4b.test",
             "o": org}).scalar_one())


def _sync_log_cursors(admin: Any, account_id: str) -> list[str | None]:
    """``provider_history_id`` of each sync-log row, oldest first."""
    with admin.connect() as c:
        return list(c.execute(text(
            "SELECT provider_history_id FROM email_sync_log "
            "WHERE account_id = CAST(:a AS uuid) ORDER BY started_at"),
            {"a": account_id}).scalars().all())


def _row_state(admin: Any, account_id: str, pmid: str) -> tuple[str, str, int] | None:
    """The id and the folder of one stored message, and its attachment count."""
    with admin.connect() as c:
        row = c.execute(text(
            "SELECT m.id::text AS id, m.folder, "
            "(SELECT count(*) FROM email_attachments a WHERE a.message_id = m.id) AS n "
            "FROM email_messages m WHERE m.account_id = CAST(:a AS uuid) "
            "AND m.provider_message_id = :p"), {"a": account_id, "p": pmid}).first()
    return None if row is None else (row.id, row.folder, int(row.n))


def _account_state(admin: Any, account_id: str) -> dict[str, Any]:
    with admin.connect() as c:
        return dict(c.execute(text(
            "SELECT last_history_id, sync_status, sync_error, initial_sync_done "
            "FROM email_accounts WHERE id = CAST(:a AS uuid)"),
            {"a": account_id}).mappings().one())


def _stored_rows(admin: Any, account_id: str) -> dict[str, tuple[str, bool]]:
    with admin.connect() as c:
        rows = c.execute(text(
            "SELECT provider_message_id, folder, is_read FROM email_messages "
            "WHERE account_id = CAST(:a AS uuid)"), {"a": account_id}).all()
    return {r.provider_message_id: (r.folder, r.is_read) for r in rows}


def _drop(admin: Any, account_id: str) -> None:
    with admin.begin() as c:
        c.execute(text("DELETE FROM email_messages WHERE account_id = "
                       "CAST(:a AS uuid)"), {"a": account_id})
    _purge(admin, [account_id])


@pytest.fixture()
def real_cycle(monkeypatch: pytest.MonkeyPatch, fake: _Gmail) -> Callable[..., Any]:
    """``_sync_account`` on the real database, with a real Gmail provider on
    the fake."""
    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: _provider())
    monkeypatch.setattr(get_settings(), "email_semantic_search_enabled", False)
    monkeypatch.setattr(sched, "_catch_up_misses", {})
    monkeypatch.setattr(sched, "_catch_up_abandoned", set())

    async def _run(dsn: str, account_id: str, org: str) -> dict[str, Any]:
        async with tenant_engine_scope(dsn):
            return await sched._sync_account(account_id, organization_id=org)

    return _run


@_DB_GATE
class TestTheCursorOnARealDatabase:
    """``gmail-history-cursor-write`` (R8, spec §12.3.5.2)."""

    async def test_the_seed_is_on_the_row_before_the_import_reads(
        self, promoted, app_engine, fake, real_cycle,  # noqa: F811
    ):
        """EM-G4b-f3. The import stops at a limit, and the sweep raises on
        page 1, so phase (d) never runs. The row still holds the seed, and
        the next cycle reads the history from it. So mail that arrived after
        the seed cannot fall between the import and the history."""
        _assert_non_priv(app_engine)
        p = promoted
        account = _gmail_account(p.admin_engine, p.org_b)
        cleared = clear_tenant()
        try:
            fake.profile = [_ok({"historyId": "500"}), _ok({"historyId": "600"})]
            fake.listing = _import_pages(["m1"], ["m2"])
            fake.message("m1", _ok(_message("m1", "INBOX")))
            fake.message("m2", REFUSED)
            fake.history = [REFUSED]
            res = await real_cycle(_dsn(p), account, p.org_b)
            assert res.get("resume_soon") is True, res
            state = _account_state(p.admin_engine, account)
            assert state["last_history_id"] == "500"
            assert state["sync_status"] == "idle"

            fake.history = [_ok({"historyId": "610"})]
            res = await real_cycle(_dsn(p), account, p.org_b)
            assert fake.requests("/history")[-1]["startHistoryId"] == ["500"]
        finally:
            release_tenant(cleared)
            _drop(p.admin_engine, account)

    async def test_the_cursor_reaches_last_history_id_and_the_next_cycle_reads_it(
        self, promoted, app_engine, fake, real_cycle,  # noqa: F811
    ):
        """Five cycles of one new Gmail mailbox, through the real SQL of
        phases (a) to (d).

        1. The first import seeds BEFORE it imports, and the sweep reads the
           history from the seed. ``last_history_id`` holds the seed.
        2. The next cycle reads two history pages from the stored cursor. An
           archive and a read mark made in Gmail reach the row, and the
           cursor is the id of the last answer.
        3. A 5xx on one fetch keeps the old position in the stored cursor.
        4. A rate limit stops the cycle, and the stored cursor stays.
        5. The message syncs, and the cursor moves on."""
        _assert_non_priv(app_engine)
        p = promoted
        account = _gmail_account(p.admin_engine, p.org_b)
        cleared = clear_tenant()
        try:
            # 1. The first import.
            fake.profile = [_ok({"historyId": "500"})]
            fake.listing = _by_label(INBOX=["m1"])
            fake.message("m1", _ok(_message("m1", "INBOX", "UNREAD")))
            fake.history = [_ok({"historyId": "500"})]
            res = await real_cycle(_dsn(p), account, p.org_b)
            assert "error" not in res, res
            state = _account_state(p.admin_engine, account)
            assert state["last_history_id"] == "500"
            assert state["initial_sync_done"] is True
            assert fake.first("/profile") < fake.first("/messages")
            assert _stored_rows(p.admin_engine, account) == {"m1": ("inbox", False)}

            # 2. Two pages from the stored cursor.
            # Each answer carries the mailbox id of its time (GM-17), so the
            # read ends at the id of the first answer (fix round 1).
            fake.history = [_pages(
                {"historyId": "520", "history": [
                    _labels_event("labelsRemoved", "m1", "INBOX", "UNREAD")]},
                {"historyId": "520", "history": [_added("m2")]})]
            fake.message("m1", _ok(_message("m1")))
            fake.message("m2", _ok(_message("m2", "INBOX")))
            res = await real_cycle(_dsn(p), account, p.org_b)
            assert "error" not in res, res
            assert fake.requests("/history")[-2]["startHistoryId"] == ["500"]
            assert _account_state(p.admin_engine, account)["last_history_id"] == "520"
            assert _stored_rows(p.admin_engine, account) == {
                "m1": ("archive", True), "m2": ("inbox", True)}

            # 3. A 5xx keeps the old position.
            fake.history = [_ok({"historyId": "530", "history": [_added("m3")]})]
            fake.message("m3", _refuse(503, "backendError"))
            res = await real_cycle(_dsn(p), account, p.org_b)
            assert "error" not in res, res
            held = _account_state(p.admin_engine, account)["last_history_id"]
            assert json.loads(held) == {"v": 1, "history_id": "520",
                                        "held_cycles": 1}

            # 4. A rate limit stops the cycle, and the cursor stays. The
            # account shows no error, and the log row keeps it (EM-G4b-f3).
            fake.history = [_refuse(429, "rateLimitExceeded")]
            res = await real_cycle(_dsn(p), account, p.org_b)
            assert res == {"synced": 0, "resume_soon": True}
            state = _account_state(p.admin_engine, account)
            assert state["last_history_id"] == held
            assert state["sync_status"] == "idle"
            assert state["sync_error"] is None

            # 5. The message syncs, and the cursor moves on.
            fake.history = [_ok({"historyId": "540", "history": [_added("m3")]})]
            fake.message("m3", _ok(_message("m3", "INBOX")))
            res = await real_cycle(_dsn(p), account, p.org_b)
            assert "error" not in res, res
            assert fake.requests("/history")[-1]["startHistoryId"] == ["520"]
            assert _account_state(p.admin_engine, account)["last_history_id"] == "540"
            assert "m3" in _stored_rows(p.admin_engine, account)
            # The sync log keeps no held cursor (review round 1 F7). The
            # failed cycle 4 wrote no cursor into its log row.
            assert _sync_log_cursors(p.admin_engine, account) == [
                "500", "520", None, None, "540"]
        finally:
            release_tenant(cleared)
            _drop(p.admin_engine, account)

    async def test_a_partial_cycle_writes_the_page_cursor_and_comes_back_soon(
        self, promoted, app_engine, fake, real_cycle, monkeypatch,  # noqa: F811
    ):
        """Acceptance 7, M4 (D-G4b-f1-2), through the real loop and the real
        SQL of phase (d).

        1. A loop cycle reads three history pages, and page 3 answers 429 on
           each try. ``last_history_id`` holds the ``id`` of the last record
           of page 2. The mail of pages 1 and 2 lands, and the mail of page
           3 does not. ``last_synced_at`` stays, ``sync_status`` is
           ``idle``, and the loop comes back soon with no back-off
           (EM-G4b-f3).
        2. The next loop cycle sends that position as ``startHistoryId``.
           The mail of page 3 lands, the cursor is the last answer, and the
           loop does not back off."""
        _assert_non_priv(app_engine)
        p = promoted
        account = _gmail_account(p.admin_engine, p.org_b)
        with p.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE email_accounts SET last_history_id = '100', "
                "initial_sync_done = true, "
                "last_synced_at = now() - interval '1 hour' "
                "WHERE id = CAST(:a AS uuid)"), {"a": account})
        with p.admin_engine.connect() as c:
            watermark = c.execute(text(
                "SELECT last_synced_at FROM email_accounts "
                "WHERE id = CAST(:a AS uuid)"), {"a": account}).scalar_one()

        class _StopLoop(Exception):
            pass

        backoffs: list[tuple[bool, int]] = []
        real_backoff = sched._next_backoff

        def _one_cycle(current: int, interval: int, *, failed: bool) -> int:
            backoffs.append((failed, real_backoff(current, interval,
                                                  failed=failed)))
            raise _StopLoop

        async def _no_hook(*_a: Any, **_k: Any) -> None:
            return None

        monkeypatch.setattr(sched, "_next_backoff", _one_cycle)
        monkeypatch.setattr(sched, "run_hook", _no_hook)

        async def _loop_once() -> None:
            async with tenant_engine_scope(_dsn(p)):
                with pytest.raises(_StopLoop):
                    await sched._account_sync_loop(
                        account, 300, organization_id=p.org_b)

        cleared = clear_tenant()
        try:
            # 1. A rate limit on page 3.
            fake.history = [_limit_on(3, *_three_pages())]
            _serve(fake, "m1", "m1b", "m2", "m3")
            await _loop_once()
            state = _account_state(p.admin_engine, account)
            assert state["last_history_id"] == "125"
            assert state["sync_status"] == "idle"
            assert sorted(_stored_rows(p.admin_engine, account)) == [
                "m1", "m1b", "m2"]
            with p.admin_engine.connect() as c:
                assert c.execute(text(
                    "SELECT last_synced_at FROM email_accounts "
                    "WHERE id = CAST(:a AS uuid)"),
                    {"a": account}).scalar_one() == watermark
            assert backoffs == [(False, 0)], backoffs

            # 2. The next cycle reads from the page-2 position.
            fake.history = [_ok({"historyId": "300", "history": [
                _record("140", **_added("m3"))]})]
            await _loop_once()
            assert fake.requests("/history")[-1]["startHistoryId"] == ["125"]
            assert _account_state(p.admin_engine, account)[
                "last_history_id"] == "300"
            assert "m3" in _stored_rows(p.admin_engine, account)
            assert backoffs[-1] == (False, 0), backoffs
        finally:
            release_tenant(cleared)
            _drop(p.admin_engine, account)

    async def test_a_deleted_draft_leaves_no_row_in_trash(
        self, promoted, app_engine, fake, real_cycle,  # noqa: F811
    ):
        """M18 (E-B2). An edit of a draft in Gmail web gives the draft a new
        message id and deletes the old one. The ``[DELETED]`` marker of the
        old id deletes its row in ``drafts``, and nothing goes to Trash. A
        deleted message in any other folder still moves to TRASH."""
        _assert_non_priv(app_engine)
        p = promoted
        account = _gmail_account(p.admin_engine, p.org_b)
        cleared = clear_tenant()
        try:
            fake.profile = [_ok({"historyId": "700"})]
            fake.listing = _by_label(INBOX=["i1"], DRAFT=["d1"])
            fake.message("i1", _ok(_message("i1", "INBOX")))
            fake.message("d1", _ok(_message("d1", "DRAFT")))
            fake.history = [_ok({"historyId": "700"})]
            res = await real_cycle(_dsn(p), account, p.org_b)
            assert "error" not in res, res
            assert _stored_rows(p.admin_engine, account) == {
                "i1": ("inbox", True), "d1": ("drafts", True)}

            fake.history = [_ok({"historyId": "710", "history": [
                _added("d2"), _deleted("d1"), _deleted("i1")]})]
            fake.message("d2", _ok(_message("d2", "DRAFT")))
            res = await real_cycle(_dsn(p), account, p.org_b)
            assert "error" not in res, res
            assert _stored_rows(p.admin_engine, account) == {
                "i1": ("TRASH", True), "d2": ("drafts", True)}, (
                "a deleted draft left a row, or a deleted mail left its folder")
        finally:
            release_tenant(cleared)
            _drop(p.admin_engine, account)

    async def test_a_real_subject_of_deleted_keeps_its_draft_row(
        self, promoted, app_engine,  # noqa: F811
    ):
        """M28 (review round 1 F3). An Outlook draft and an IMAP draft whose
        REAL subject is "[DELETED]" keep their rows and their attachments, as
        on main: each moves to TRASH. Only a Gmail marker, which sets
        ``deletion_marker``, deletes a draft row."""
        _assert_non_priv(app_engine)
        p = promoted
        boxes = {kind: _gmail_account(p.admin_engine, p.org_b, provider=kind)
                 for kind in ("microsoft", "imap", "gmail")}
        folders = {"microsoft": "drafts", "imap": "Drafts", "gmail": "drafts"}
        floor = datetime(2000, 1, 1, tzinfo=UTC)
        cleared = clear_tenant()
        try:
            async with tenant_engine_scope(_dsn(p)):
                async with core._tenant_session(p.org_b) as db:
                    for kind, account in boxes.items():
                        await upsert_message(db, account, _draft(
                            f"{kind}-d1", folders[kind]), reclaim=False)
                before = {kind: _row_state(p.admin_engine, account, f"{kind}-d1")
                          for kind, account in boxes.items()}
                async with core._tenant_session(p.org_b) as db:
                    for kind in ("microsoft", "imap"):
                        real = _draft(f"{kind}-d1", folders[kind],
                                      subject="[DELETED]")
                        await sched._write_messages(
                            db, boxes[kind], [real], floor, reclaim=False)
                    await sched._write_messages(
                        db, boxes["gmail"], [gmail_mod._deleted_marker("gmail-d1")],
                        floor, reclaim=False)
            for kind in ("microsoft", "imap"):
                row_id, folder, attachments = before[kind]
                assert (folder, attachments) == (folders[kind], 1), kind
                assert _row_state(p.admin_engine, boxes[kind], f"{kind}-d1") == (
                    row_id, "TRASH", 1), f"the {kind} draft lost its row"
            assert before["gmail"] is not None
            assert _row_state(p.admin_engine, boxes["gmail"], "gmail-d1") is None
        finally:
            release_tenant(cleared)
            for account in boxes.values():
                _drop(p.admin_engine, account)


def _draft(pmid: str, folder: str, *, subject: str = "Quote") -> EmailMessage:
    """A draft with one attachment, in the shape that each provider gives."""
    return EmailMessage(
        provider_message_id=pmid, thread_id=f"t-{pmid}", folder=folder,
        subject=subject, body_text="Please send it.", snippet="Please send it.",
        has_attachments=True,
        attachments=[Attachment(id=f"a-{pmid}", filename="quote.pdf",
                                mime_type="application/pdf", size_bytes=10,
                                provider_attachment_id=f"att-{pmid}")],
        received_at=datetime.now(UTC) - timedelta(minutes=5))
