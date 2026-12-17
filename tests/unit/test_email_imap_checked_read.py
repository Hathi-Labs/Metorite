"""Task 6066: no read shows or stores the text of ANOTHER IMAP mail.

A UID names a mail only until the server builds the folder again. Each test
here imports a real mail, then the fake server builds INBOX again, with a new
UIDVALIDITY, and the stored UID names another mail.

* The pane: the open, "Load full message", the HTML and the file list.
* The draft: ``hydrate_message_body`` and ``BodyFetch``.
* The sync: the backfill of empty bodies.
* R8: :class:`TestOnARealDatabase`, the SQL of each read and the row itself.

Run: ``uv run pytest tests/unit/test_email_imap_checked_read.py -q -rs``
"""
from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from email.message import EmailMessage
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from email_ingestion import body_backfill
from email_ingestion.providers import imap as imap_mod
from email_ingestion.providers.base import (
    ProviderFileRefused,
    StoredMail,
    read_stored_mail,
)
from email_ingestion.providers.imap import IMAPProvider
from fastapi import HTTPException
from gateway.routes.email import core
from gateway.routes.email.automation import drafting
from gateway.routes.email.transport import messages
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_attachment_text import (  # noqa: F401
    _DB_GATE,
    OWNER,
    _assert_non_priv,
    _bound,
    _purge,
    _unbound,
    _user,
    app_engine,
    promoted,
)
from tests.unit.test_email_imap_files import _mail, _Server

SECRET = "The salary list of another person"
MID = "44444444-4444-4444-8444-444444444444"


def _other(tag: str = "B") -> EmailMessage:
    msg = _mail(tag)
    msg.set_content(SECRET)
    msg.add_alternative(f"<p>{SECRET}</p>", subtype="html")
    msg.add_attachment(b"%PDF x", maintype="application", subtype="pdf",
                       filename="salaries.pdf")
    return msg


def _no_id(tag: str = "A", parent: str | None = None) -> EmailMessage:
    msg = _mail(tag)
    del msg["Message-ID"]
    if parent:
        msg["In-Reply-To"] = parent
    return msg


class _World:
    """One stored row with an empty body, and the server that holds its mail."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, mail: EmailMessage) -> None:
        self.raw = mail.as_bytes()
        self.server = _Server({"INBOX": [(self.raw, set())], "Archive": [], "Trash": []})
        self.stored: Any = None
        self.writes: list[str] = []
        self.cached: list[Any] = []
        world = self

        class _Db:
            async def execute(self, statement: Any, params: Any = None) -> Any:
                sql = " ".join(str(statement).split())
                if not sql.startswith("SELECT"):
                    world.writes.append(sql)
                row = world.stored if " AS own_id" in sql else world.row
                rows = [] if "FROM email_attachments" in sql else [row]
                return SimpleNamespace(fetchone=lambda: rows[0] if rows else None,
                                       fetchall=lambda: rows)

            @asynccontextmanager
            async def begin_nested(self):
                yield self

        @asynccontextmanager
        async def _session(*_a: Any, **_k: Any):
            yield _Db()

        async def _for_message(_db: Any, _mid: str, _user: str) -> Any:
            return self.provider(), "1", "acct", None

        async def _remember(*args: Any) -> None:
            world.cached.append(args)

        self.db = _Db()
        self.row = SimpleNamespace(
            id=MID, provider_message_id="1", thread_id="t", account_id="acct",
            folder="inbox", labels=[], from_address={"email": "a@b.test"}, to_addresses=[],
            cc_addresses=[], bcc_addresses=[], subject="Mail A", body_text="", body_html=None,
            snippet="", has_attachments=True, is_read=True, is_starred=False, is_flagged=False,
            importance="normal", categories=[], received_at=None, synced_at=None,
            snoozed_until=None, stored_bytes=0, provider="imap", credentials_encrypted="x")
        monkeypatch.setattr(messages, "_tenant_session", _session)
        monkeypatch.setattr(messages, "_provider_for_message", _for_message)
        monkeypatch.setattr(core, "_provider_for_message", _for_message)
        monkeypatch.setattr(messages, "_decrypt_credentials", lambda _b: ({}, None))
        monkeypatch.setattr(messages, "_instantiate_provider", lambda *_a: world.provider())
        monkeypatch.setattr(messages, "_remember_html", _remember)
        monkeypatch.setattr(messages.html_tier, "from_provider", lambda: True)

    def provider(self) -> IMAPProvider:
        p = IMAPProvider({})
        p._get_imap = AsyncMock(return_value=self.server)  # type: ignore[method-assign]
        p.authenticate = AsyncMock(return_value=True)  # type: ignore[method-assign]
        return p

    async def imported(self, *, old: bool = False) -> StoredMail:
        """The row as the import stores it. An *old* one is from before task
        4100: its id is in ``thread_id``."""
        [msg] = (await self.provider().sync_messages(None)).messages
        self.server.log.clear()
        own = None if old else msg.internet_message_id
        self.stored = StoredMail(own, own or msg.thread_id, msg.received_at)
        self.row.received_at = msg.received_at
        return self.stored

    def rebuild(self, other: EmailMessage, keep: str | None = None) -> None:
        """The server builds INBOX again. UID 1 is *other* now. The mail of the
        row goes to the folder *keep*, or it is gone."""
        self.server.boxes["INBOX"] = {1: (other.as_bytes(), set())}
        self.server.uidvalidity += 1
        if keep:
            self.server.boxes[keep][7] = (self.raw, set())

    async def read(self, **kw: Any) -> Any:
        return await read_stored_mail(self.provider(), "1", self.stored, **kw)


# ── The pane and the draft ──────────────────────────────────────────────────


@pytest.fixture
async def rebuilt(monkeypatch) -> _World:
    world = _World(monkeypatch, _mail())
    await world.imported()
    world.rebuild(_other())
    return world


async def test_an_open_shows_the_notice_and_stores_nothing(rebuilt) -> None:
    got = await messages.get_message(MID, _user(OWNER), mark_read=False, trim=False)
    assert (got.body_text, got.body_html, got.attachments) == ("", None, [])
    assert "could not confirm" in (got.body_notice or "")
    assert "your mail program" in (got.body_notice or "") and got.body_retry is False
    assert SECRET not in got.model_dump_json() and "salaries" not in got.model_dump_json()
    assert rebuilt.writes == []
    # One read of the mail, and no second search for its files.
    assert sum("BODY.PEEK[]" in x for x in rebuilt.server.log) == 1


async def test_the_file_list_of_a_stored_body_stores_no_file_of_another_mail(rebuilt) -> None:
    rebuilt.row.body_text = "The stored text."
    got = await messages.get_message(MID, _user(OWNER), mark_read=False, trim=False)
    assert (got.body_text, got.attachments, got.attachments_status) == (
        "The stored text.", [], "failed")
    assert rebuilt.writes == []


async def test_load_full_message_is_refused_with_words(rebuilt) -> None:
    with pytest.raises(HTTPException) as err:
        await messages.get_full_body(MID, _user(OWNER))
    assert (err.value.status_code, "could not confirm" in err.value.detail) == (404, True)


async def test_the_html_is_refused_and_never_cached(rebuilt) -> None:
    with pytest.raises(HTTPException) as err:
        await messages.get_message_html(MID, prefetch=False, user=_user(OWNER))
    assert err.value.status_code == 502
    assert rebuilt.cached == []


async def test_a_draft_gets_no_text_and_the_member_reads_why(rebuilt) -> None:
    with pytest.raises(HTTPException) as err:
        await core.hydrate_message_body(rebuilt.db, MID, OWNER)
    assert (err.value.status_code, "could not confirm" in err.value.detail) == (404, True)
    assert rebuilt.writes == []


@pytest.mark.parametrize(("body", "raises"), [("", True), ("My own words", False)])
async def test_draft_with_ai_stops_a_new_reply_only(monkeypatch, rebuilt, body, raises) -> None:
    fetch = await core.BodyFetch.load(rebuilt.db, MID, OWNER)
    assert fetch is not None
    await fetch.fetch(bound_s=20)
    assert (fetch.body_text, fetch.needs_store()) == (None, False)
    assert fetch.refused is not None

    async def _block_1(self: Any, *_a: Any) -> None:
        self.phased = SimpleNamespace(
            fetch=fetch, row=rebuilt.row, fetch_and_embed=AsyncMock(), read_side=AsyncMock())
        self.ctx, self.signature, self.about = {"body": ""}, "", ""

    composed = AsyncMock(return_value=({"draft": "x"}, ""))
    monkeypatch.setattr(drafting._ComposeStep, "block_1", _block_1)
    monkeypatch.setattr(drafting, "_tenant_session", messages._tenant_session)
    monkeypatch.setattr(drafting, "_compose_draft", composed)
    req = drafting.ComposeAssistRequest(
        account_id="acct", message_id=MID, mode="reply", body=body)
    if raises:
        with pytest.raises(HTTPException) as err:
            await drafting._compose_assist_run(req, _user(OWNER))
        assert "could not confirm" in err.value.detail
        assert composed.await_count == 0
    else:
        assert await drafting._compose_assist_run(req, _user(OWNER)) == {"draft": "x"}


async def test_the_backfill_stores_no_body_of_another_mail(monkeypatch, rebuilt) -> None:
    rebuilt.server.boxes["Archive"][7] = (rebuilt.raw, set())
    cand = body_backfill.BodyCandidate(MID, "1", rebuilt.stored)
    monkeypatch.setattr(body_backfill, "_REFUSED", {})
    assert await body_backfill.fetch_bodies(rebuilt.provider(), "acct", [cand]) == []
    assert body_backfill._REFUSED == {"acct": {MID}}
    # It looks nowhere else, because the sync waits for it.
    assert not any("SEARCH" in x for x in rebuilt.server.log)


# ── A normal mail still reads ───────────────────────────────────────────────


@pytest.mark.parametrize("old", [False, True], ids=["new-row", "old-row"])
async def test_a_normal_mail_reads_everywhere(monkeypatch, old) -> None:
    world = _World(monkeypatch, _mail())
    await world.imported(old=old)
    got = await messages.get_message(MID, _user(OWNER), mark_read=False, trim=False)
    assert got.body_text.strip() == "The body of the mail." and got.body_notice is None
    assert [w for w in world.writes if "SET body_text" in w]
    full = await messages.get_full_body(MID, _user(OWNER))
    assert (full["body_text"].strip(), full["subject"]) == ("The body of the mail.", "Mail A")
    html = await messages.get_message_html(MID, prefetch=False, user=_user(OWNER))
    assert html.source == "none"
    body = await core.hydrate_message_body(world.db, MID, OWNER)
    assert body.strip() == "The body of the mail."
    cand = body_backfill.BodyCandidate(MID, "1", world.stored)
    [one] = await body_backfill.fetch_bodies(world.provider(), "acct", [cand])
    assert one.body_text == "The body of the mail."
    assert world.server.boxes["INBOX"][1][1] == set(), "the read set a flag"


async def test_a_normal_read_costs_three_commands(monkeypatch) -> None:
    world = _World(monkeypatch, _mail())
    await world.imported()
    await world.read()
    assert len(world.server.log) == 3, world.server.log


async def test_a_moved_mail_is_found(monkeypatch) -> None:
    world = _World(monkeypatch, _mail())
    await world.imported()
    world.rebuild(_other(), keep="Archive")
    got = await world.read()
    assert (got.body_text.strip(), got.provider_message_id) == ("The body of the mail.", "1")


# ── A mail with no Message-ID ───────────────────────────────────────────────


async def test_the_date_proves_a_mail_with_no_message_id(monkeypatch) -> None:
    world = _World(monkeypatch, _no_id())
    stored = await world.imported()
    assert (stored.own_id, stored.message_id) == (None, None)
    assert (await world.read()).body_text.strip() == "The body of the mail."
    assert len(world.server.log) == 4, "one more command, for the date"


@pytest.mark.parametrize("case", ["another-date", "no-date", "same-date-with-an-id"])
async def test_no_date_is_no_proof(monkeypatch, case) -> None:
    world = _World(monkeypatch, _no_id())
    stored = await world.imported()
    other = _other() if case == "same-date-with-an-id" else _no_id("C")
    world.rebuild(other)
    if case == "no-date":
        world.stored = StoredMail()
    if case == "same-date-with-an-id":
        world.server.arrivals[other.as_bytes()] = (
            f"{stored.received_at:%d-%b-%Y %H:%M:%S} +0000")
    with pytest.raises(ProviderFileRefused):
        await world.read()


async def test_the_parent_of_a_reply_with_no_message_id_is_another_mail(monkeypatch) -> None:
    """The import stores the In-Reply-To as the thread id of such a reply. So
    the stored id is the one of the parent, and UID 1 is the parent now."""
    world = _World(monkeypatch, _no_id(parent="<B@test>"))
    stored = await world.imported()
    assert (stored.own_id, stored.message_id) == (None, "<B@test>")
    assert (await world.read()).body_text.strip() == "The body of the mail."
    world.rebuild(_other("B"))
    with pytest.raises(ProviderFileRefused):
        await world.read()


async def test_a_reply_with_no_message_id_is_not_its_parent(monkeypatch) -> None:
    world = _World(monkeypatch, _mail("A"))
    await world.imported()
    reply = _no_id("C", parent="<A@test>")
    world.rebuild(reply)
    with pytest.raises(ProviderFileRefused):
        await world.read()


#: The ids that Python cuts before the ``@``, and some that it does not.
ODD_IDS = [
    "<a:b@c.test>", "<2024 1234@c.test>", "<a,b@c.test>", "<a(1)@c.test>",
    "<a;b@c.test>", "<a\tb@c.test>", "<a\\b@c.test>", "<a\r\n b@c.test>",
    "<\r\n a@c.test>", "<a@b@c.test>", "<@c.test>", "<>", "a@c.test", "<cut",
    "<a@[1.2.3.4]>", "<a..b@c.test>", "=?utf-8?q?=3Ca=40x=3E?=",
]


@pytest.mark.parametrize("old", [False, True], ids=["new-row", "old-row"])
@pytest.mark.parametrize("odd", ODD_IDS)
async def test_a_mail_with_an_odd_id_that_never_moved_reads(monkeypatch, odd, old) -> None:
    raw = _mail().as_bytes().replace(b"<A@test>", odd.encode(), 1)
    world = _World(monkeypatch, _mail())
    world.server.boxes["INBOX"] = {1: (raw, set())}
    await world.imported(old=old)
    words = "The body of the mail."
    got = await messages.get_message(MID, _user(OWNER), mark_read=False, trim=False)
    assert got.body_text.strip() == words, (odd, world.stored)
    assert (await messages.get_full_body(MID, _user(OWNER)))["body_text"].strip() == words
    await messages.get_message_html(MID, prefetch=False, user=_user(OWNER))
    assert (await core.hydrate_message_body(world.db, MID, OWNER)).strip() == words
    cand = body_backfill.BodyCandidate(MID, "1", world.stored)
    assert await body_backfill.fetch_bodies(world.provider(), "acct", [cand])


async def test_a_cut_id_still_needs_the_date(monkeypatch) -> None:
    """``<a:b@x>`` and ``<a:z@x>`` are both stored as ``<a``."""
    world = _World(monkeypatch, _mail())
    for n, tag in enumerate((b"<a:b@x>", b"<a:z@x>"), 1):
        raw = _mail().as_bytes().replace(b"<A@test>", tag, 1) + b"x" * n
        world.server.boxes["INBOX"] = {1: (raw, set())}
        if n == 1:
            stored = await world.imported()
            assert stored.own_id == "<a"
            await world.read()
    with pytest.raises(ProviderFileRefused):
        await world.read()


async def test_a_row_that_took_another_mail_during_the_read_is_not_written(monkeypatch) -> None:
    """The sync gave the row to mail B after the read of mail A began."""
    world = _World(monkeypatch, _mail())
    await world.imported()

    def _sync() -> None:
        world.stored = StoredMail("<B@test>", "<B@test>", None)

    world.server.on_fetch = _sync
    await messages.get_message(MID, _user(OWNER), mark_read=False, trim=False)
    await world.imported()
    await core.hydrate_message_body(world.db, MID, OWNER)
    await world.imported()
    fetch = await core.BodyFetch.load(world.db, MID, OWNER)
    assert fetch is not None
    await fetch.fetch(bound_s=20)
    assert fetch.body_text
    await fetch.store(world.db)
    stored = await world.imported()
    [one] = await body_backfill.fetch_bodies(
        world.provider(), "acct", [body_backfill.BodyCandidate(MID, "1", stored)])
    await body_backfill.write_bodies(world.db, "acct", [one])
    assert world.writes == []


async def test_a_search_that_did_not_finish_keeps_the_button(monkeypatch, rebuilt) -> None:
    def _slow(*_a: Any) -> Any:
        raise OSError("slow")

    monkeypatch.setattr(imap_mod, "_searched_folders", _slow)
    got = await messages.get_message(MID, _user(OWNER), mark_read=False, trim=False)
    assert got.body_retry is True and "Try again" in (got.body_notice or "")
    assert rebuilt.writes == []


async def test_a_large_mail_has_its_own_words(monkeypatch) -> None:
    world = _World(monkeypatch, _mail())
    await world.imported()
    monkeypatch.setattr(imap_mod, "FILE_MAIL_MAX_BYTES", 10)
    with pytest.raises(ProviderFileRefused) as err:
        await world.read()
    assert (err.value.status, "its text cannot" in err.value.reason) == (413, True)


async def test_gmail_and_outlook_read_as_before() -> None:
    provider = SimpleNamespace(
        get_message=AsyncMock(return_value="full"),
        get_message_body=AsyncMock(return_value="body"))
    assert await read_stored_mail(provider, "x", None) == "full"
    assert await read_stored_mail(provider, "x", None, body_only=True) == "body"
    db = AsyncMock()
    assert await core._stored_mail(db, "gmail", MID) is None
    assert await core._stored_mail(db, provider, MID) is None
    assert db.execute.await_count == 0


# ── R8: the SQL on a real database ──────────────────────────────────────────


@_DB_GATE
class TestOnARealDatabase:
    @pytest.mark.parametrize("same", [True, False], ids=["same-mail", "another-mail"])
    async def test_the_row_takes_its_own_text_or_none(
        self, monkeypatch, promoted, app_engine, same,  # noqa: F811
    ) -> None:
        _assert_non_priv(app_engine)
        world = _World(monkeypatch, _mail())
        monkeypatch.undo()  # the real session, SQL and seam
        stored = await world.imported()
        assert stored.received_at is not None
        if not same:
            world.rebuild(_other())
        org, member = promoted.org_a, f"chk-{uuid.uuid4().hex[:8]}@em-t11.test"
        for module in (core, messages):
            monkeypatch.setattr(module, "_decrypt_credentials", lambda _b: ({}, None))
            monkeypatch.setattr(module, "_instantiate_provider",
                                lambda *_a: world.provider())
        monkeypatch.setattr(messages.html_tier, "from_provider", lambda: True)
        with promoted.admin_engine.begin() as c:
            acc = str(c.execute(text(
                "INSERT INTO email_accounts (user_id, provider, email_address, "
                "credentials_encrypted, organization_id) VALUES (:u, 'imap', :u, 'x', "
                "CAST(:o AS uuid)) RETURNING id"), {"u": member, "o": org}).scalar_one())
            mid = str(c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
                "internet_message_id, folder, from_address, to_addresses, subject, "
                "body_text, received_at, organization_id) VALUES (CAST(:a AS uuid), '1', "
                "'<A@test>', '<A@test>', 'inbox', '{}'::jsonb, '[]'::jsonb, 's', '', :r, "
                "CAST(:o AS uuid)) RETURNING id"),
                {"a": acc, "o": org, "r": stored.received_at}).scalar_one())

        def _row() -> dict[str, Any]:
            with promoted.admin_engine.begin() as c:
                return dict(c.execute(text(
                    "SELECT * FROM email_messages WHERE id = CAST(:m AS uuid)"),
                    {"m": mid}).mappings().one())

        before, user = _row(), _user(member, org)
        words = "The body of the mail."
        dsn = promoted.app_url.render_as_string(hide_password=False)
        try:
            async with tenant_engine_scope(dsn):
                with _bound(org):
                    async with core._tenant_session() as db:
                        [cand] = await body_backfill.select_missing_bodies(db, acc)
                        assert cand.stored == StoredMail(
                            "<A@test>", "<A@test>", stored.received_at)
                        monkeypatch.setattr(body_backfill, "_REFUSED", {acc: {cand.id}})
                        assert await body_backfill.select_missing_bodies(db, acc) == []
                        assert await body_backfill.still_the_mail(db, mid, cand.stored)
                        assert not await body_backfill.still_the_mail(
                            db, mid, StoredMail("<B@test>"))
                    fetched = await body_backfill.fetch_bodies(
                        world.provider(), acc, [cand])
                    assert len(fetched) == int(same)
                    if same:
                        full = await messages.get_full_body(mid, user)
                        assert full["body_text"].strip() == words
                        async with core._tenant_session() as db:
                            body = await core.hydrate_message_body(db, mid, member)
                        assert body.strip() == words == _row()["body_text"].strip()
                    else:
                        for call in (messages.get_full_body(mid, user),
                                     messages.get_message_html(mid, prefetch=False, user=user)):
                            with pytest.raises(HTTPException):
                                await call
                        async with core._tenant_session() as db:
                            with pytest.raises(HTTPException) as err:
                                await core.hydrate_message_body(db, mid, member)
                            assert err.value.status_code == 404
                            load = await core.BodyFetch.load(db, mid, member)
                        assert load is not None and load.stored == cand.stored
                    got = await messages.get_message(mid, user, mark_read=False, trim=False)
            if same:
                assert got.body_text.strip() == words
            else:
                assert got.body_text == "" and got.body_notice
                assert _row() == before
                assert SECRET not in json.dumps(_row(), default=str)
            assert stored.received_at - before["received_at"] < timedelta(seconds=1)
        finally:
            _purge(promoted.admin_engine, [acc])

    @pytest.mark.parametrize(("folder", "pid", "known"), [
        ("sent", "Sent:1", True), ("sent", "1", False), ("drafts", "Drafts:1", False),
        ("inbox", "1", True)])
    async def test_an_old_sent_row_reads_by_its_thread_id_and_its_date(
        self, monkeypatch, promoted, app_engine, folder, pid, known,  # noqa: F811
    ) -> None:
        """A row from before task 4100 has its id in ``thread_id``. The prefix
        of a re-keyed Sent row proves the mailbox of its UID."""
        _assert_non_priv(app_engine)
        world = _World(monkeypatch, _mail())
        monkeypatch.undo()
        stored = await world.imported(old=True)
        world.server.boxes["Sent"] = dict(world.server.boxes["INBOX"])
        org = promoted.org_a
        with promoted.admin_engine.begin() as c:
            acc = str(c.execute(text(
                "INSERT INTO email_accounts (user_id, provider, email_address, "
                "credentials_encrypted, organization_id) VALUES (:u, 'imap', :u, 'x', "
                "CAST(:o AS uuid)) RETURNING id"),
                {"u": f"old-{uuid.uuid4().hex[:8]}@em-t11.test", "o": org}).scalar_one())
            mid = str(c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
                "folder, from_address, to_addresses, subject, body_text, received_at, "
                "organization_id) VALUES (CAST(:a AS uuid), :p, '<A@test>', :f, "
                "'{}'::jsonb, '[]'::jsonb, 's', '', :r, CAST(:o AS uuid)) RETURNING id"),
                {"a": acc, "p": pid, "f": folder, "o": org,
                 "r": stored.received_at}).scalar_one())
        dsn = promoted.app_url.render_as_string(hide_password=False)
        try:
            async with tenant_engine_scope(dsn):
                with _bound(org):
                    async with core._tenant_session() as db:
                        got = await core._stored_mail(db, "imap", mid)
            assert got == StoredMail(None, "<A@test>" if known else None, stored.received_at)
            if known:
                mail = await read_stored_mail(world.provider(), pid, got)
                assert mail.body_text.strip() == "The body of the mail."
            else:
                with pytest.raises(ProviderFileRefused):
                    await read_stored_mail(world.provider(), pid, got)
        finally:
            _purge(promoted.admin_engine, [acc])
