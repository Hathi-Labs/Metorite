"""Task 5225: the IMAP import by date, the older pages and the range control.

Spec: ``project-docs/specs/email_app_master_plan.md`` §10.4.18. Owner
decisions D-EM-10 and D-EM-11.

R7 fences named here:

* ``email-imap-import-by-date``: ``IMAPProvider.import_batches`` reads every
  mail of INBOX and Sent in the range, newest first by date, and none
  older than the floor or the ceiling of 180 days.
* ``email-imap-import-uidvalidity``: a change of UIDVALIDITY during an import
  loses no mail of the range, and a mailbox that keeps changing fails.
* ``email-imap-import-resume``: an import pauses, resumes from the date that
  it reached, and stops at the storage limit.
* ``email-imap-sweep-by-uid``: the recurring sweep searches by UID and never
  moves its cursor past a mail that it did not read.
* ``email-imap-load-older``: ``list_messages`` pages down to the ceiling.
* ``email-imap-import-range``: the create route and ``update_account`` write
  the range, and each refusal changes nothing.

The server is :class:`DatedImap` in memory: no network is used. Its SQL half
is ``test_email_imap_import_r8.py``.
"""
from __future__ import annotations

import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.providers.imap as imap_mod
import email_ingestion.scheduler as sched
from acb_auth.roles import UserContext, UserRole
from email_ingestion import import_window
from email_ingestion.providers.imap import IMAPProvider
from fastapi import HTTPException
from gateway.routes.email.transport import accounts, folders

USER = UserContext(
    email="m@contoso.test", role=UserRole.EMPLOYEE,
    organization_id="00000000-0000-0000-0000-0000000000a1")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def _ago(days: float) -> datetime:
    return _now() - timedelta(days=days)


def _internal(at: datetime) -> str:
    return (f"{at.day:2d}-{_MONTHS[at.month - 1]}-{at.year} "
            f"{at:%H:%M:%S} {at:%z}")


def _day(text_date: str):
    day, month, year = text_date.split("-")
    return datetime(int(year), _MONTHS.index(month) + 1, int(day), tzinfo=UTC).date()


class DatedImap:
    """The part of ``imaplib.IMAP4`` that the import, the sweep and the older
    pages use. Each mailbox maps a UID to its internal date.

    It reads a bare sequence set as sequence numbers, as a real server does,
    so a UID range must say ``UID``. ``n:*`` includes the highest UID even
    when it is below ``n`` (RFC 9051)."""

    def __init__(self, inbox: list[datetime], **others: list[datetime]) -> None:
        self.boxes: dict[str, dict[int, datetime]] = {
            name: {i + 1: at for i, at in enumerate(dates)}
            for name, dates in {"INBOX": inbox, **others}.items()}
        self.validity = 7
        self.validities: dict[str, int] = {}
        self.flags: dict[str, str] = {}
        self.deleted: set[tuple[str, int]] = set()
        self.refused: set[str] = set()
        self.refusal = b"no permission"
        self.selected = "INBOX"
        self.selects: list[str] = []
        self.fetched_full: list[list[int]] = []
        self.searches: list[tuple[str, ...]] = []
        self.on_full_fetch = None

    def renumber(self) -> None:
        """A rebuild of INBOX: new UIDs and a new UIDVALIDITY."""
        dates = list(self.boxes["INBOX"].values())
        self.boxes["INBOX"] = {1000 + i: at for i, at in enumerate(reversed(dates))}
        self.validity += 1

    def noop(self):
        return ("OK", [b""])

    def list(self):
        return ("OK", [
            f'(\\HasNoChildren {self.flags.get(name, "")}) "/" "{name}"'.encode()
            for name in self.boxes])

    def select(self, name: str, readonly: bool = False):
        self.selects.append(name.strip('"'))
        if name.strip('"') in self.refused:
            return ("NO", [self.refusal])
        self.selected = name.strip('"')
        return ("OK", [str(len(self.boxes[self.selected])).encode()])

    def status(self, name: str, _items: str):
        box = self.boxes[name.strip('"')]
        line = (f"{name} (UIDNEXT {max(box, default=0) + 1} "
                f"UIDVALIDITY {self.validities.get(name.strip(chr(34)), self.validity)})")
        return ("OK", [line.encode()])

    def uid(self, command: str, *args: Any):
        if command == "SEARCH":
            return self._search(list(args[1:]))
        assert command == "FETCH", command
        return self._fetch(*args)

    def _search(self, keys: list[str]):
        self.searches.append(tuple(keys))
        box = self.boxes[self.selected]
        found = sorted(box)
        while keys:
            key = keys.pop(0)
            if key == "SINCE":
                day = _day(keys.pop(0))
                found = [u for u in found if box[u].date() >= day]
            elif key == "BEFORE":
                day = _day(keys.pop(0))
                found = [u for u in found if box[u].date() < day]
            elif key == "UID":
                low, high = keys.pop(0).split(":")
                top = max(box, default=0)
                a, b = (top if v == "*" else int(v) for v in (low, high))
                found = [u for u in found if min(a, b) <= u <= max(a, b)]
            elif key == "UNDELETED":
                found = [u for u in found if (self.selected, u) not in self.deleted]
            elif key not in ("ALL", "UNSEEN"):
                raise AssertionError(f"a search key with no UID keyword: {key}")
        return ("OK", [" ".join(str(u) for u in found).encode()])

    def _fetch(self, wanted: str, items: str):
        box = self.boxes[self.selected]
        uids = [int(u) for u in wanted.split(",") if int(u) in box]
        if "BODY" not in items:
            return ("OK", [
                f'{u} (UID {u} INTERNALDATE "{_internal(box[u])}")'.encode()
                for u in uids])
        assert "BODY.PEEK[]" in items, "a read must leave the mail unread"
        self.fetched_full.append(uids)
        if self.on_full_fetch is not None:
            self.on_full_fetch()
            box = self.boxes[self.selected]
            uids = [u for u in uids if u in box]
        data: list[Any] = []
        for u in uids:
            body = (f"From: S <s@x.test>\r\nSubject: {_name(box[u])}\r\n"
                    f"Message-ID: <{u}@x.test>\r\n\r\nbody").encode()
            data.append((
                f'{u} (UID {u} INTERNALDATE "{_internal(box[u])}" '
                f"BODY[] {{{len(body)}}}".encode(), body))
            # A server may name an attribute after the literal.
            data.append(b" FLAGS (\\Seen))")
        return ("OK", data)


def _name(at: datetime) -> str:
    return f"mail {at.isoformat()}"


def _provider(server: DatedImap) -> IMAPProvider:
    p = IMAPProvider({})
    p._get_imap = AsyncMock(return_value=server)  # type: ignore[method-assign]
    return p


def _daily(days: int) -> list[datetime]:
    """One mail a day, the oldest first, so the UID order is the date order."""
    return [_ago(d + 0.5) for d in range(days - 1, -1, -1)]


async def _collect(batches) -> list[list[Any]]:
    return [b async for b in batches]


def _flat(batches) -> list[Any]:
    return [m for b in batches for m in b]


# ── 1. The import by date ───────────────────────────────────────────────────


async def test_the_import_reads_the_range_newest_first_in_batches() -> None:
    server = DatedImap(_daily(250))
    # A client moved an old mail into INBOX: a high UID with an old date.
    server.boxes["INBOX"][900] = moved = _ago(60.2)
    floor = import_window.since_for_months(3)
    estimates: list[int | None] = []

    async def _estimate(n):
        estimates.append(n)

    batches = await _collect(_provider(server).import_batches(
        floor, size=25, on_estimate=_estimate))
    got = _flat(batches)
    dates = [m.received_at for m in got]
    want = [at for at in server.boxes["INBOX"].values() if at >= floor]
    assert sorted(dates) == sorted(want) and moved in dates
    assert dates == sorted(dates, reverse=True), "a resume needs date order"
    assert estimates == [len(want)] and [len(b) for b in batches][:2] == [25, 25]
    assert all(m.is_read and m.folder == "INBOX" for m in got)
    # It asks the server for the range, and fetches nothing outside it.
    assert server.searches[0][0] == "SINCE"
    assert sum(len(u) for u in server.fetched_full) == len(want)


async def test_the_ceiling_binds_a_since_that_asks_for_more() -> None:
    server = DatedImap(_daily(250))
    got = _flat(await _collect(_provider(server).import_batches(_ago(900))))
    assert len(got) == 180
    assert min(m.received_at for m in got) >= import_window.ceiling() - timedelta(minutes=1)


async def test_the_edge_of_the_floor_is_exact() -> None:
    """``SINCE`` compares days. The exact time decides, in any zone."""
    floor = import_window.since_for_months(1)
    ist = __import__("datetime").timezone(timedelta(hours=5, minutes=30))
    inside = (floor + timedelta(minutes=5)).replace(microsecond=0).astimezone(ist)
    outside = floor - timedelta(minutes=5)
    server = DatedImap([outside, inside])
    got = _flat(await _collect(_provider(server).import_batches(floor)))
    assert [m.received_at for m in got] == [inside]


async def test_since_is_honoured_by_the_deep_sync() -> None:
    """"Clean older mail" and "Process past emails" pass a ``since``."""
    server = DatedImap(_daily(250))
    since = _ago(150)
    res = await _provider(server).sync_messages(None, deep=True, since=since)
    assert len(res.messages) == 150
    assert min(m.received_at for m in res.messages) >= since
    assert res.new_history_id == "250:7"


# ── 1b. Sent, and no Drafts ─────────────────────────────────────────────────


async def test_the_import_reads_inbox_and_sent_by_date() -> None:
    server = DatedImap(_daily(120), Sent=_daily(250), Archive=[_ago(3)])
    floor = import_window.since_for_months(3)
    estimates: list[int | None] = []

    async def _estimate(n):
        estimates.append(n)

    got = _flat(await _collect(_provider(server).import_batches(
        floor, size=25, on_estimate=_estimate)))
    by_folder = {f: [m for m in got if m.folder == f] for f in ("INBOX", "sent")}
    for name, folder in (("INBOX", "INBOX"), ("Sent", "sent")):
        want = sorted(at for at in server.boxes[name].values() if at >= floor)
        assert sorted(m.received_at for m in by_folder[folder]) == want, name
    assert len(got) == sum(map(len, by_folder.values())) == estimates[0]
    dates = [m.received_at for m in got]
    assert dates == sorted(dates, reverse=True), "one resume point serves each folder"
    assert all(m.provider_message_id.isdigit() for m in by_folder["INBOX"])
    assert all(m.provider_message_id.startswith("Sent:") for m in by_folder["sent"])
    assert len({m.provider_message_id for m in got}) == len(got)


async def test_the_import_reads_no_drafts_folder() -> None:
    """Drafts is deferred (§10.4.18), by its flag and by its name."""
    server = DatedImap(
        [_ago(1)], Sent=[_ago(2)], Drafts=[_ago(3)], Entwurf=[_ago(4)])
    server.flags = {"Entwurf": "\\Drafts"}
    estimates: list[int | None] = []

    async def _estimate(n):
        estimates.append(n)

    got = _flat(await _collect(_provider(server).import_batches(
        None, on_estimate=_estimate)))
    assert [m.folder for m in got] == ["INBOX", "sent"] and estimates == [2]
    deep = await _provider(server).sync_messages(None, deep=True)
    assert {m.folder for m in deep.messages} == {"INBOX", "sent"}
    assert not {"Drafts", "Entwurf"} & set(server.selects)


async def test_the_ceiling_and_a_resume_bind_sent() -> None:
    server = DatedImap(_daily(30), Sent=_daily(250))
    got = _flat(await _collect(_provider(server).import_batches(_ago(900))))
    assert min(m.received_at for m in got) >= import_window.ceiling() - timedelta(minutes=1)
    assert [m.folder for m in got].count("sent") == 180

    p = _provider(server)
    gen = p.import_batches(None, size=40)
    first = await anext(gen)
    await gen.aclose()
    until = min(m.received_at for m in first)
    rest = _flat(await _collect(p.import_batches(None, until=until, size=40)))
    assert {m.provider_message_id for m in [*first, *rest]} == {
        m.provider_message_id for m in got}
    assert max(m.received_at for m in rest) <= until


async def test_the_special_use_flag_finds_a_sent_folder_of_any_name() -> None:
    server = DatedImap([], Gesendet=[_ago(2)], Sent=[_ago(4)])
    server.flags = {"Gesendet": "\\Sent"}
    got = _flat(await _collect(_provider(server).import_batches(None)))
    assert [m.provider_message_id for m in got] == ["Gesendet:1"]


async def test_a_deleted_sent_mail_stays_out_of_the_import_and_the_pages() -> None:
    server = DatedImap([], Sent=[_ago(3), _ago(2)])
    server.deleted = {("Sent", 1)}
    got = _flat(await _collect(_provider(server).import_batches(None)))
    assert [m.provider_message_id for m in got] == ["Sent:2"]
    page, _token = await _provider(server).list_messages(
        folder="Sent", canonical_override="sent")
    assert [m.provider_message_id for m in page] == ["Sent:2"]


async def test_a_folder_that_will_not_open_leaves_the_inbox_import() -> None:
    server = DatedImap([_ago(1)], Sent=[_ago(2)])
    server.refused = {"Sent"}
    got = _flat(await _collect(_provider(server).import_batches(None)))
    assert [m.folder for m in got] == ["INBOX"]


@pytest.mark.parametrize("answer", [b"[INUSE] busy", b"[UNAVAILABLE] later"])
async def test_a_folder_that_refuses_for_now_fails_the_import(answer) -> None:
    """EM-T6h (task 6919). Else the import ends as done with no Sent mail."""
    server = DatedImap([_ago(1)], Sent=[_ago(2)])
    server.refused, server.refusal = {"Sent"}, answer
    box = _provider(server)
    with pytest.raises(RuntimeError, match="Cannot select the sent folder"):
        await _collect(box.import_batches(None))
    assert box.import_folders == frozenset()
    server.refused = set()
    assert len(_flat(await _collect(box.import_batches(None)))) == 2
    assert box.import_folders == {"inbox", "sent"}


async def test_each_refusal_fails_the_import_of_a_hard_resync() -> None:
    """EM-T6h. Its Sent mail is deleted here, so a skip would lose it. A plan
    that a new UIDVALIDITY starts again obeys the rule too."""
    server = DatedImap(_daily(4), Sent=[_ago(2)])
    box = _provider(server)
    box.import_waits_for_all = True
    server.refused = {"Sent"}
    with pytest.raises(RuntimeError, match="Cannot select the sent folder"):
        await _collect(box.import_batches(None))
    server.refused = set()
    gen = box.import_batches(None, size=1)
    await anext(gen)
    server.renumber()
    server.refused = {"Sent"}
    with pytest.raises(RuntimeError, match="Cannot select the sent folder"):
        await _collect(gen)


async def test_a_uidvalidity_change_of_sent_alone_loses_no_mail() -> None:
    server = DatedImap(_daily(30), Sent=_daily(30))
    gen = _provider(server).import_batches(None, size=10)
    got = list(await anext(gen))
    sent = list(server.boxes["Sent"].values())
    server.boxes["Sent"] = {500 + i: at for i, at in enumerate(sent)}
    server.validities["Sent"] = 99
    got += _flat(await _collect(gen))
    for name, folder in (("INBOX", "INBOX"), ("Sent", "sent")):
        want = set(server.boxes[name].values())
        assert {m.received_at for m in got if m.folder == folder} == want, name


async def test_the_sweep_reads_the_inbox_only() -> None:
    server = DatedImap([_ago(1)], Sent=[_ago(1)])
    res = await _provider(server).sync_messages(None)
    assert [m.folder for m in res.messages] == ["INBOX"]


@pytest.mark.parametrize("folder", ["drafts", "Drafts", "draft"])
async def test_a_backfill_of_imap_drafts_is_refused(monkeypatch, folder) -> None:
    """No provider is built, no row is written, and the list stops."""
    class _Db:
        async def execute(self, *_a: Any, **_k: Any):
            return SimpleNamespace(fetchone=lambda: SimpleNamespace(
                provider="imap", credentials_encrypted="x", stored_bytes=0))

    @asynccontextmanager
    async def _session():
        yield _Db()

    async def _resolve(_db, account_id, _owner, **_k):
        return account_id

    def _no_provider(*_a: Any):
        raise AssertionError("a refused backfill builds no provider")

    monkeypatch.setattr(folders, "_tenant_session", _session)
    monkeypatch.setattr(folders, "resolve_account_filter", _resolve)
    monkeypatch.setattr(folders, "_instantiate_provider", _no_provider)
    out = await folders.backfill_folder(
        "11111111-1111-1111-1111-111111111111",
        folders.BackfillRequest(folder=folder), user=USER)
    assert out == {"synced": 0, "next_page_token": None, "exhausted": True}


# ── 2. A change of UIDVALIDITY ──────────────────────────────────────────────


async def test_a_uidvalidity_change_during_an_import_loses_no_mail() -> None:
    server = DatedImap(_daily(120))
    floor = import_window.since_for_months(3)
    want = {_name(at) for at in server.boxes["INBOX"].values() if at >= floor}
    gen = _provider(server).import_batches(floor, size=20)
    got = list(await anext(gen))
    server.renumber()
    got += _flat(await _collect(gen))
    assert {m.subject for m in got} == want
    # The second plan starts at the point reached, not at the newest mail.
    assert len(got) <= len(want) + 1


async def test_a_change_inside_a_fetch_drops_that_batch() -> None:
    """The UIDs of a plan name other mails after a rebuild."""
    server = DatedImap(_daily(60))
    floor = import_window.since_for_months(1)
    want = {_name(at) for at in server.boxes["INBOX"].values() if at >= floor}

    def _once() -> None:
        server.on_full_fetch = None
        server.renumber()

    server.on_full_fetch = _once
    got = _flat(await _collect(_provider(server).import_batches(floor, size=10)))
    assert sorted(m.subject for m in got) == sorted(want)


async def test_a_mailbox_that_keeps_changing_fails() -> None:
    server = DatedImap(_daily(30))
    server.on_full_fetch = server.renumber
    with pytest.raises(RuntimeError, match="UIDVALIDITY"):
        await _collect(_provider(server).import_batches(None, size=10))
    assert len(server.fetched_full) == imap_mod.IMPORT_REPLANS + 1


# ── 3. Pause, resume and the storage limit, through the scheduler ───────────


class _Meter:
    """The meter of one run: it reads the limit after ``fits`` batches."""

    full_meters = 0

    def __init__(self, fits: int) -> None:
        self.fits = fits

    async def before_write(self, _db, _pids) -> None:
        return None

    async def after_write(self, _db, _pids) -> int:
        self.fits -= 1
        return 10**15 if self.fits < 0 else 0


async def _run_core(
    monkeypatch, provider: IMAPProvider, *, reached: datetime | None = None,
    fits: int = 10**6,
) -> tuple[list[Any], list[tuple[str, dict]], dict[str, Any]]:
    written: list[Any] = []
    log: list[tuple[str, dict]] = []

    class _Db:
        async def execute(self, stmt, params=None):
            log.append((" ".join(str(stmt).split()), dict(params or {})))

    @asynccontextmanager
    async def _session(_org=None):
        yield _Db()

    async def _write(_db, _aid, batch, _floor, **_kw):
        written.extend(batch)
        return batch, 0, 0

    monkeypatch.setattr(sched, "tenant_session", _session)
    monkeypatch.setattr(sched, "_write_messages", _write)
    monkeypatch.setattr(sched.storage, "ImportMeter", lambda _aid: _Meter(fits))
    tally: dict[str, Any] = {"written": 0, "limit": False}
    row = SimpleNamespace(import_reached_at=reached, import_count=len(written))
    await sched._run_import(
        "org", "acc", provider, row, floor=import_window.since_for_months(3),
        progress=True, tally=tally)
    return written, log, tally


async def test_an_import_pauses_and_resumes_from_the_date_it_reached(
        monkeypatch) -> None:
    server = DatedImap(_daily(120))
    monkeypatch.setattr(IMAPProvider, "IMPORT_CYCLE_MAILS", 30)
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 30)
    first, log, tally = await _run_core(monkeypatch, _provider(server))
    assert tally["paused"] is True and len(first) == 30
    reached = [p["reached"] for s, p in log if "reached" in p][-1]
    assert reached == min(m.received_at for m in first)
    assert not any("import_phase = 'done'" in s for s, _ in log)

    monkeypatch.setattr(IMAPProvider, "IMPORT_CYCLE_MAILS", 500)
    rest, log, tally = await _run_core(
        monkeypatch, _provider(server), reached=reached)
    floor = import_window.since_for_months(3)
    want = {_name(at) for at in server.boxes["INBOX"].values() if at >= floor}
    assert {m.subject for m in first + rest} == want
    assert any("import_phase = 'done'" in s for s, _ in log)


async def test_the_storage_limit_stops_the_import(monkeypatch) -> None:
    server = DatedImap(_daily(120))
    monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 20)
    written, log, tally = await _run_core(monkeypatch, _provider(server), fits=1)
    assert tally["limit"] is True and len(written) == 40
    assert len(server.fetched_full) == 2, "it fetches no batch past the limit"
    assert any("import_phase = 'limit'" in s for s, _ in log)


# ── 4. The recurring sweep ──────────────────────────────────────────────────


async def test_the_sweep_searches_by_uid_and_returns_nothing_new() -> None:
    server = DatedImap(_daily(50))
    res = await _provider(server).sync_messages("50:7")
    assert res.messages == [] and res.new_history_id == "50:7"
    assert server.searches == [("UID", "51:*")]


async def test_the_sweep_cursor_stops_at_the_last_mail_it_read(monkeypatch) -> None:
    server = DatedImap(_daily(50))
    monkeypatch.setattr(imap_mod, "SWEEP_MAX_MAILS", 20)
    p = _provider(server)
    first = await p.sync_messages("5:7", max_results=10)
    assert [len(first.messages), first.new_history_id] == [20, "25:7"]
    second = await p.sync_messages(first.new_history_id, max_results=10)
    third = await p.sync_messages(second.new_history_id, max_results=10)
    assert third.new_history_id == "50:7"
    # EM-T6i: the scheduler keeps its watermark while new mail is left.
    assert [r.rate_limited for r in (first, second, third)] == [True, True, False]
    seen = first.messages + second.messages + third.messages
    assert sorted(int(m.provider_message_id) for m in seen) == list(range(6, 51))


async def test_a_new_uidvalidity_reads_the_newest_and_the_catch_up() -> None:
    server = DatedImap(_daily(100))
    p = _provider(server)
    res = await p.sync_messages("40:3", max_results=10)
    assert len(res.messages) == 10 and res.new_history_id == "100:7"
    res = await p.sync_messages(
        None, max_results=10, since=_ago(90), catch_up=_ago(40))
    # The search takes one day of margin on the catch-up side.
    assert 40 <= len(res.messages) <= 42 and res.rate_limited is False


async def test_a_new_uidvalidity_reads_a_long_pause_in_shares(monkeypatch) -> None:
    """EM-T6i. It trusts ``since`` past 180 days, and it loses no mail."""
    server = DatedImap(_daily(300))
    monkeypatch.setattr(imap_mod, "SWEEP_MAX_MAILS", 100)
    p = _provider(server)
    cursor, seen, flags = "40:3", [], []
    for _ in range(3):
        res = await p.sync_messages(
            cursor, max_results=10, since=_ago(250), catch_up=_ago(250))
        cursor = res.new_history_id
        seen += [int(m.provider_message_id) for m in res.messages]
        flags.append(res.rate_limited)
    assert flags == [True, True, False] and cursor == "300:7"
    assert len(seen) == len(set(seen)) and set(range(51, 301)) <= set(seen)


# ── 5. Load older ───────────────────────────────────────────────────────────


async def test_load_older_pages_from_the_stored_mail_to_the_ceiling() -> None:
    server = DatedImap(_daily(250))
    p = _provider(server)
    stored = _ago(30.5)
    token: str | None = p.older_than_token(stored)
    got: list[Any] = []
    pages = 0
    while token:
        page, token = await p.list_messages(
            folder="INBOX", max_results=40, page_token=token,
            canonical_override="inbox")
        got += page
        pages += 1
    floor = import_window.ceiling()
    older = {_name(at) for at in server.boxes["INBOX"].values()
             if floor <= at <= stored}
    assert older <= {m.subject for m in got}
    assert min(m.received_at for m in got) >= floor and pages == 4
    assert len(got) == len({m.provider_message_id for m in got})


async def test_a_token_of_another_uidvalidity_starts_at_the_newest() -> None:
    server = DatedImap(_daily(30))
    page, token = await _provider(server).list_messages(
        max_results=5, page_token="u:3:4", canonical_override="inbox")
    assert max(int(m.provider_message_id) for m in page) == 30
    assert token == "u:7:26"


async def test_a_page_of_another_folder_keeps_its_namespaced_ids() -> None:
    server = DatedImap([], Sent=[_ago(40), _ago(2)])
    page, token = await _provider(server).list_messages(
        folder="Sent", max_results=100, canonical_override="sent")
    assert [m.provider_message_id for m in page] == ["Sent:2", "Sent:1"]
    assert {m.folder for m in page} == {"sent"} and token is None


class _OneRow:
    def __init__(self, row: Any) -> None:
        self.row = row
        self.calls: list[tuple[str, dict]] = []

    async def execute(self, stmt, params=None):
        self.calls.append((" ".join(str(stmt).split()), dict(params or {})))
        row = self.row

        class _R:
            def fetchone(self):
                return row

        return _R()


async def test_the_first_backfill_page_starts_at_the_stored_mail() -> None:
    p = IMAPProvider({})
    at = _ago(20)
    db = _OneRow(SimpleNamespace(received_at=at))
    token = await folders._first_page_token(db, "a", "inbox", "imap", p, None)
    assert token == f"d:{at.isoformat()}"
    assert db.calls[0][1]["pattern"] == "^[0-9]+$"
    await folders._first_page_token(db, "a", "sent", "imap", p, None)
    assert db.calls[1][1]["pattern"] == "^.*:[0-9]+$"
    # A token of the client, another provider and an empty folder.
    assert await folders._first_page_token(db, "a", "inbox", "imap", p, "u:7:3") == "u:7:3"
    assert await folders._first_page_token(db, "a", "inbox", "gmail", p, None) is None
    assert len(db.calls) == 2
    assert await folders._first_page_token(
        _OneRow(None), "a", "inbox", "imap", p, None) is None


# ── 6. The range: the create route, the update route and the chat tool ──────


def test_a_new_mailbox_takes_the_columns_of_its_range() -> None:
    now = _now()
    none = import_window.first_connect_columns(0, now)
    assert none == {"import_since": now, "initial_sync_done": True,
                    "import_phase": "done"}
    three = import_window.first_connect_columns(3, now)
    assert three == {"import_since": now - timedelta(days=90),
                     "initial_sync_done": False, "import_phase": None}


@pytest.mark.parametrize("bad", [7, -1])
async def test_the_create_route_refuses_a_range_outside_0_to_6(bad) -> None:
    req = accounts.CreateAccountRequest(
        provider="imap", email_address="m@contoso.test", import_months=bad,
        credentials={k: "x" for k in (
            "imap_host", "imap_port", "imap_username", "imap_password",
            "smtp_host", "smtp_port")})
    with pytest.raises(HTTPException) as caught:
        await accounts.create_account(req, user=USER)
    assert caught.value.status_code == 400


@pytest.mark.parametrize("bad", [True, "3", 2.5])
def test_the_range_is_a_strict_integer(bad) -> None:
    with pytest.raises(ValueError):
        accounts.CreateAccountRequest(
            provider="imap", email_address="m@x.test", credentials={},
            import_months=bad)
    with pytest.raises(ValueError):
        accounts.AccountUpdateModel(import_months=bad)


@pytest.fixture()
def no_sync(monkeypatch):
    started: list[str] = []

    async def _refresh(account_id, *, organization_id=None):
        started.append(account_id)

    async def _resolve(_db, raw, _owner, **_kw):
        return raw

    monkeypatch.setattr(sched, "refresh_account_sync", _refresh)
    monkeypatch.setattr(accounts, "resolve_account_filter", _resolve)
    return started


def _wire_accounts(monkeypatch, found: Any) -> list[str]:
    """``update_account`` on one fake session. ``found`` is the row of the
    ownership read. Returns the statements."""
    sql: list[str] = []
    row = SimpleNamespace(
        id="acc-1", provider="imap", email_address="m@contoso.test", label=None,
        avatar_color=None, sync_enabled=True, sync_status="idle", sync_error=None,
        last_synced_at=None, initial_sync_done=False, import_since=_now(),
        onboarding_done_at=None, color_slot=1, created_at=_now(),
        in_all_inboxes=True, import_phase=None, import_count=None,
        import_estimate=None, import_reached_at=None, stored_bytes=0)

    class _Db:
        async def execute(self, stmt, params=None):
            flat = " ".join(str(stmt).split())
            sql.append(flat)
            answer = row if flat.startswith("UPDATE") else found

            class _R:
                def fetchone(self):
                    return answer

            return _R()

    @asynccontextmanager
    async def _session(*_a):
        yield _Db()

    async def _labels(_db, _owner):
        return {}, {}

    monkeypatch.setattr(accounts, "_tenant_session", _session)
    monkeypatch.setattr(accounts, "_display_labels", _labels)
    return sql


def _update(**body: Any):
    return accounts.update_account(
        "acc-1", accounts.AccountUpdateModel(**body), user=USER)


async def test_a_new_range_runs_the_first_import_again(monkeypatch, no_sync) -> None:
    sql = _wire_accounts(monkeypatch, SimpleNamespace(provider="imap", stored_bytes=0))
    model = await _update(import_months=6)
    write = next(s for s in sql if s.startswith("UPDATE"))
    for clause in ("import_since = :import_since", "initial_sync_done = false",
                   "import_reached_at = NULL", "import_phase = NULL"):
        assert clause in write
    assert model.initial_sync_done is False
    assert no_sync == ["acc-1"], "the loop starts at once"


@pytest.mark.parametrize(("found", "body", "code"), [
    (None, {"import_months": 3}, 404),
    (SimpleNamespace(provider="gmail", stored_bytes=0), {"import_months": 3}, 400),
    (SimpleNamespace(provider="imap", stored_bytes=10**15), {"import_months": 3}, 409),
    (SimpleNamespace(provider="imap", stored_bytes=0), {"import_months": 0}, 400),
    (SimpleNamespace(provider="imap", stored_bytes=0), {"import_months": 7}, 400),
    (SimpleNamespace(provider="imap", stored_bytes=0),
     {"import_months": 3, "label": "x"}, 400),
])
async def test_a_refused_range_writes_nothing(
        monkeypatch, no_sync, found, body, code) -> None:
    sql = _wire_accounts(monkeypatch, found)
    with pytest.raises(HTTPException) as caught:
        await _update(**body)
    assert caught.value.status_code == code
    assert not [s for s in sql if s.startswith("UPDATE")] and no_sync == []


async def test_a_running_sync_refuses_the_new_range(monkeypatch, no_sync) -> None:
    sql = _wire_accounts(monkeypatch, SimpleNamespace(provider="imap", stored_bytes=0))
    monkeypatch.setattr(accounts, "REMOVAL_LOCK_WAIT_S", 0.05)
    async with sched.hold_mailbox("acc-1", wait_secs=1):
        with pytest.raises(HTTPException) as caught:
            await _update(import_months=3)
    assert caught.value.status_code == 409
    assert not [s for s in sql if s.startswith("UPDATE")] and no_sync == []


async def test_the_chat_tool_sends_the_range_after_the_card(monkeypatch) -> None:
    from tests.unit.test_email_p2b_writes import agents

    sent: list[tuple[str, dict]] = []
    cards: list[str] = []

    async def _patch(path, body):
        sent.append((path, body))

    async def _card(title, *_a, **_k):
        cards.append(title)
        return None

    async def _where(_account_id):
        return "m@contoso.test"

    monkeypatch.setattr(agents, "_patch", _patch)
    monkeypatch.setattr(agents, "_card_refusal", _card)
    monkeypatch.setattr(agents, "_mailbox_name", _where)
    out = await agents.update_account("acc-1", import_months=6)
    assert sent == [("/email/accounts/acc-1", {"import_months": 6})]
    assert cards and "6 months" in cards[0] and "started" in out
    for refused in ({"import_months": 7}, {"import_months": 3, "name": "x"}):
        assert (await agents.update_account("acc-1", **refused)).startswith(
            "Nothing changed")
    assert len(sent) == 1


async def test_a_folder_name_with_no_quotes_is_read() -> None:
    """Dovecot sends ``Sent`` as an atom. "Load older" opens that name."""

    class _Lists(DatedImap):
        def list(self):
            return ("OK", [b'(\\HasNoChildren \\Sent) "/" Sent',
                           b'(\\HasNoChildren) "." "Old Work"',
                           b'(\\HasNoChildren) "/" INBOX'])

        def status(self, name: str, _items: str):
            return ("OK", [f"{name} (MESSAGES 3 UNSEEN 1)".encode()])

    found = await _provider(_Lists([])).list_folders()
    assert [f.provider_folder_id for f in found] == ["Sent", "Old Work", "INBOX"]


def test_the_pattern_of_a_stored_uid_matches_both_id_shapes() -> None:
    assert re.match("^[0-9]+$", "41") and not re.match("^[0-9]+$", "Sent:41")
    assert re.match("^.*:[0-9]+$", imap_mod.imap_message_id("Sent", "41"))
