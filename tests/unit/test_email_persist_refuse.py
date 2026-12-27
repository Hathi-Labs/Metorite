"""DIG-1 (task 5252): the one upsert seam refuses an empty mail row.

The rule (``email_app_master_plan.md`` §24.4, R7). ``persist.refusal_class``
gives ``empty_shell`` when ALL of these are true: ``received_at`` is None,
the ``internet_message_id`` is empty, the sender address is empty, the
subject is empty or ``(no subject)``, ``body_text``, ``body_html`` and
``snippet`` are each empty, no recipient has an address, and the message
has no attachment. ``persist.upsert_message`` then runs no SQL,
writes one ``email.upsert_refused account=<id> class=empty_shell`` line and
returns False. The check runs after the ``update_only`` branch of task 5248,
so an Outlook stub keeps its state write, and before the reclaim.

Each section below feeds the REAL parser of a provider, never a hand-made
message, because the parser decides the defaults (``(no subject)``, an
empty snippet, a missing date).

(a) Each provider can make a shell, and the upsert refuses it.
(b) Each real draft, a mail with no Message-ID, a mail with only a body,
    a recipient or an attachment, and the Gmail ``[DELETED]`` marker pass.
(c) Only ``persist.py`` and the drafting route insert into ``email_messages``.
(d) R8: on a real database, a refused shell writes no row, and a normal
    message and a mail with only an attachment still insert.

Mutation: drop the ``refusal_class`` branch of ``upsert_message``, and the
tests of section (a) and the R8 class fail.
"""
from __future__ import annotations

import logging
import os
import re
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from aiosmtpd.smtp import Envelope
from email_ingestion import inbound, scheduler
from email_ingestion.persist import EMPTY_SHELL, refusal_class, upsert_message
from email_ingestion.providers.base import EmailAddress, EmailMessage
from email_ingestion.providers.gmail import GmailProvider, _deleted_marker
from email_ingestion.providers.imap import _parse_imap_raw_message
from email_ingestion.providers.outlook import OutlookProvider

_ROOT = Path(__file__).resolve().parents[2]
_ACCOUNT = "acct-dig1"
_PERSIST_LOGGER = "email_ingestion.persist"


def _gmail() -> GmailProvider:
    return GmailProvider({"access_token": "x", "refresh_token": "y"})


def _outlook() -> OutlookProvider:
    return OutlookProvider({"access_token": "x", "refresh_token": "y"})


# ── the empty item of each provider ─────────────────────────────────────────

_GMAIL_ID = "18c0dig1shell"
_IMAP_ID = "INBOX:4242"
_OUTLOOK_ID = "AAMkDig1-shell_id="


def _gmail_shell(**extra: Any) -> EmailMessage:
    """A Gmail message with no headers and no ``internalDate``."""
    return _gmail()._parse_gmail_message({"id": _GMAIL_ID, **extra})


def _imap_shell() -> EmailMessage:
    """A bare MIME message with an INTERNALDATE that does not parse."""
    msg = _parse_imap_raw_message("\r\n", _IMAP_ID, [], "not a date")
    assert msg is not None
    return msg


def _outlook_shell() -> EmailMessage:
    """A Graph item that task 5248 does not mark: a REST id and a
    ``receivedDateTime`` that does not parse, so the parse gives no date."""
    msg = _outlook()._parse_graph_message(
        {"id": _OUTLOOK_ID, "receivedDateTime": "not a date", "subject": ""})
    assert msg.update_only is False
    return msg


_SHELLS = {"gmail": _gmail_shell, "imap": _imap_shell, "outlook": _outlook_shell}


class _RecordingDb:
    """A session that records each statement. Each statement returns one
    row, so an INSERT reads as a write."""

    def __init__(self) -> None:
        self.sql: list[str] = []

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        self.sql.append(str(stmt))
        return SimpleNamespace(first=lambda: ("row",), fetchall=list,
                               fetchone=lambda: None)


def _refusal_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records
            if "email.upsert_refused" in r.getMessage()]


# ── (a) each provider can make a shell, and the upsert refuses it ──────────


@pytest.mark.parametrize("provider", sorted(_SHELLS))
def test_the_parser_makes_a_shell(provider):
    msg = _SHELLS[provider]()
    assert msg.received_at is None
    assert refusal_class(msg) == EMPTY_SHELL


@pytest.mark.parametrize("provider", sorted(_SHELLS))
@pytest.mark.parametrize("on_conflict", ["update", "nothing"])
async def test_the_upsert_refuses_a_shell(provider, on_conflict, caplog):
    msg = _SHELLS[provider]()
    db = _RecordingDb()
    with caplog.at_level(logging.INFO, logger=_PERSIST_LOGGER):
        out = await upsert_message(db, _ACCOUNT, msg, on_conflict=on_conflict,
                                   reclaim=True, mark_invite=True)
    assert out is False  # never None: the scheduler counts `is not False`
    assert db.sql == []  # no INSERT, no reclaim UPDATE, no attachment
    lines = _refusal_lines(caplog)
    assert lines == [f"email.upsert_refused account={_ACCOUNT} class=empty_shell"]
    assert msg.provider_message_id not in lines[0]


async def test_a_mail_with_only_an_attachment_is_kept(caplog):
    """An attachment keeps the mail: the upsert inserts the row and the
    attachment."""
    msg = _gmail_shell(payload={"parts": [{
        "filename": "plan.pdf", "mimeType": "application/pdf",
        "body": {"attachmentId": "att-1", "size": 10}}]})
    assert msg.attachments and msg.received_at is None
    assert refusal_class(msg) is None
    db = _RecordingDb()
    with caplog.at_level(logging.INFO, logger=_PERSIST_LOGGER):
        assert await upsert_message(db, _ACCOUNT, msg) is True
    assert len(db.sql) == 2
    assert "INSERT INTO email_messages" in db.sql[0]
    assert "email_attachments" in db.sql[1]
    assert _refusal_lines(caplog) == []


@pytest.mark.parametrize("provider", sorted(_SHELLS))
def test_a_parser_shell_has_no_recipient_and_no_attachment(provider):
    """The empty lists of the parser count as empty."""
    msg = _SHELLS[provider]()
    assert not any(a.email for a in
                   msg.to_addresses + msg.cc_addresses + msg.bcc_addresses)
    assert not msg.attachments and not msg.has_attachments


def test_the_inbound_receiver_never_makes_a_shell(monkeypatch):
    """The inbound receiver stamps ``received_at`` with the arrival time on
    each mail, so it cannot make a shell. An empty mail from an empty
    envelope sender still has a date."""
    msg = _run_inbound(monkeypatch, b"\r\n", mail_from="")
    assert msg.received_at is not None
    assert refusal_class(msg) is None


async def test_an_outlook_stub_keeps_its_state_write():
    """Task 5248: the stub branch runs first, so a stub with ``isRead``
    still updates its stored row. The shell check never sees it."""
    msg = _outlook()._parse_graph_message({"id": _OUTLOOK_ID, "isRead": True})
    assert msg.update_only is True
    assert refusal_class(msg) == EMPTY_SHELL
    db = _RecordingDb()
    await upsert_message(db, _ACCOUNT, msg, reclaim=True)
    assert len(db.sql) == 1 and db.sql[0].lstrip().startswith("UPDATE")
    assert "INSERT" not in db.sql[0]


def test_an_outlook_id_with_slash_or_plus_is_marked_at_parse():
    """N3: the id form is checked at the Outlook parse (task 5248), never in
    ``persist.py``. An IMAP id can hold ``/`` or ``+``."""
    msg = _outlook()._parse_graph_message({
        "id": "AAMk/a+b=", "receivedDateTime": "2026-12-01T10:00:00Z",
        "internetMessageId": "<a@b>", "subject": "Hello"})
    assert msg.update_only is True
    imap = _parse_imap_raw_message("Subject: Hi\r\n\r\nx", "Lists/a+b:7", [], "")
    assert imap is not None and refusal_class(imap) is None
    src = (_ROOT / "apps/services/email_ingestion/email_ingestion/persist.py"
           ).read_text(encoding="utf-8")
    assert not re.search(r"""["']/["']\s+in\s""", src)
    assert not re.search(r"""["']\+["']\s+in\s""", src)


# ── (b) a real message is never refused ─────────────────────────────────────


def _run_inbound(monkeypatch, raw: bytes, mail_from: str) -> EmailMessage:
    import asyncio

    seen: list[Any] = []

    async def fake_persist(msg: Any) -> None:
        seen.append(msg)

    monkeypatch.setattr(inbound, "_inbound_account_id", "acct-1")
    monkeypatch.setattr(inbound, "_persist_message", fake_persist)
    envelope = Envelope()
    envelope.original_content = raw
    envelope.mail_from = mail_from
    envelope.rcpt_tos = ["member@company.test"]
    asyncio.run(inbound.InboundHandler()._parse_and_persist(envelope))
    assert len(seen) == 1
    return seen[0]


def _gmail_draft() -> EmailMessage:
    """A Gmail draft with ``internalDate`` and no From, no Message-ID and
    no subject."""
    return _gmail()._parse_gmail_message(
        {"id": "18c0draft", "labelIds": ["DRAFT"], "internalDate": "1764583200000"})


def _imap_draft() -> EmailMessage:
    """An IMAP draft with no subject and a recipient."""
    msg = _parse_imap_raw_message(
        "To: bob@example.test\r\n\r\n", "Drafts:9", ["\\Draft"],
        "01-Dec-2026 10:00:00 +0000")
    assert msg is not None
    return msg


def _outlook_draft() -> EmailMessage:
    """An Outlook draft with a Message-ID and no date."""
    return _outlook()._parse_graph_message({
        "id": "AAMkDraft-1_x=", "subject": "", "isDraft": True,
        "internetMessageId": "<draft-1@example.prod.outlook.com>",
        "from": None, "toRecipients": [], "bodyPreview": ""})


def _body_only() -> EmailMessage:
    """A mail with a body and nothing else."""
    msg = _parse_imap_raw_message("\r\nHello there", "INBOX:5", [], "not a date")
    assert msg is not None
    return msg


_KEPT = {
    "gmail_draft": _gmail_draft,
    "imap_draft": _imap_draft,
    "outlook_draft": _outlook_draft,
    "body_only": _body_only,
    "gmail_deleted_marker": lambda: _deleted_marker(_GMAIL_ID),
}


@pytest.mark.parametrize("name", sorted(_KEPT))
def test_a_real_message_is_not_refused(name):
    msg = _KEPT[name]()
    assert getattr(msg, "update_only", False) is False
    assert refusal_class(msg) is None


def test_the_drafts_hold_the_field_that_keeps_them():
    """Each draft passes on its own field, not on a default of the test."""
    assert _gmail_draft().received_at is not None
    assert _gmail_draft().internet_message_id is None
    assert _imap_draft().received_at is not None
    assert _imap_draft().subject == "(no subject)"
    # DIG-4a (task 5378): the draft now has an estimated date. Its
    # Message-ID still keeps it on its own, with the date taken away.
    assert _outlook_draft().received_at_estimated is True
    assert _outlook_draft().internet_message_id
    assert refusal_class(replace(_outlook_draft(), received_at=None)) is None


def test_an_inbound_mail_with_no_message_id_is_not_refused(monkeypatch):
    msg = _run_inbound(monkeypatch, b"To: member@company.test\r\n\r\n",
                       mail_from="")
    assert msg.thread_id is None and msg.internet_message_id is None
    assert refusal_class(msg) is None


@pytest.mark.parametrize("field,value", [
    ("received_at", datetime(2026, 12, 1, tzinfo=UTC)),
    ("internet_message_id", "<m@x>"),
    ("from_address", EmailAddress(name="", email="a@b.test")),
    ("subject", "Hello"),
    ("body_text", "x"),
    ("body_html", "<p>x</p>"),
    ("snippet", "x"),
    ("to_addresses", [EmailAddress(name="", email="to@b.test")]),
    ("cc_addresses", [EmailAddress(name="", email="cc@b.test")]),
    ("bcc_addresses", [EmailAddress(name="", email="bcc@b.test")]),
    ("attachments", [SimpleNamespace(filename="a.pdf")]),
    ("has_attachments", True),
])
def test_one_field_keeps_the_message(field, value):
    msg = EmailMessage(provider_message_id="p1", thread_id=None, folder="INBOX")
    assert refusal_class(msg) == EMPTY_SHELL
    setattr(msg, field, value)
    assert refusal_class(msg) is None


@pytest.mark.parametrize("field", ["to_addresses", "cc_addresses", "bcc_addresses"])
@pytest.mark.parametrize("value", [
    [], None, "[]", [EmailAddress(name="Bob", email="")],
    [SimpleNamespace(name="", email=None)],
])
def test_an_empty_recipient_list_is_no_recipient(field, value):
    msg = EmailMessage(provider_message_id="p1", thread_id=None, folder="INBOX")
    setattr(msg, field, value)
    assert refusal_class(msg) == EMPTY_SHELL


def test_a_sender_with_no_address_is_no_sender():
    msg = EmailMessage(provider_message_id="p1", thread_id=None, folder="INBOX",
                       from_address=EmailAddress(name="Bob", email=""))
    assert refusal_class(msg) == EMPTY_SHELL


async def test_the_write_counts_the_refusals_once(caplog):
    """``_write_messages`` keeps a refused message in its list, because the
    reconcile reads the listed set, and logs one count line. The count
    leaves out a refused message, and so does ``_storable``."""
    shell, real = _gmail_shell(), _gmail_draft()
    db = _RecordingDb()
    floor = datetime(2000, 1, 1, tzinfo=UTC)
    with caplog.at_level(logging.INFO):
        kept, _, changed = await scheduler._write_messages(
            db, _ACCOUNT, [shell, real], floor)
    assert kept == [shell, real]
    assert changed == 1
    assert scheduler._storable(kept) == [real]
    lines = [r.getMessage() for r in caplog.records
             if "email.sync_refused" in r.getMessage()]
    assert lines == [f"email.sync_refused account={_ACCOUNT} count=1"]


async def test_no_refusal_writes_no_count_line(caplog):
    db = _RecordingDb()
    floor = datetime(2000, 1, 1, tzinfo=UTC)
    with caplog.at_level(logging.INFO):
        await scheduler._write_messages(
            db, _ACCOUNT, [_gmail_draft(), _deleted_marker(_GMAIL_ID)], floor)
    assert "email.sync_refused" not in caplog.text


class _StoredCategoriesDb(_RecordingDb):
    """A session whose category read finds a stored row for each id."""

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        self.sql.append(str(stmt))
        pids = (params or {}).get("pids") or []
        rows = [SimpleNamespace(provider_message_id=p, categories=["Old"])
                for p in pids]
        return SimpleNamespace(first=lambda: ("row",), fetchall=lambda: rows,
                               fetchone=lambda: None)


async def test_a_refused_shell_never_feeds_the_label_learner():
    # Gmail answered its label list, so only the refusal keeps the shell out
    # (task 6635 keeps out a mail with no honest label list).
    gmail = _gmail()
    gmail._label_ids_by_name = {"inbox": "INBOX"}
    gmail._listed_label_ids = {"INBOX"}
    shell = gmail._parse_gmail_message({"id": _GMAIL_ID})
    real = gmail._parse_gmail_message({
        "id": "18c0draft", "labelIds": ["DRAFT"],
        "internalDate": "1764583200000"})
    db = _StoredCategoriesDb()
    floor = datetime(2000, 1, 1, tzinfo=UTC)
    _, label_changes, _ = await scheduler._write_messages(
        db, _ACCOUNT, [shell, real], floor, learn_labels=True)
    assert [m for m, _ in label_changes] == [real]


def test_the_backfill_route_does_not_count_a_refusal():
    src = (_ROOT / "apps/services/gateway/gateway/routes/email/transport/folders.py"
           ).read_text(encoding="utf-8")
    assert "and refusal_class(msg) is None):\n                        synced += 1" in src


def test_the_write_keeps_its_three_values():
    """N6: ``_write_messages`` still returns three values. An open PR unpacks
    them."""
    src = (_ROOT / "apps/services/email_ingestion/email_ingestion/scheduler.py"
           ).read_text(encoding="utf-8")
    assert "return kept, label_changes, changed\n" in src


# ── (c) only two writers insert a mail row ──────────────────────────────────

_INSERT = re.compile(r"INSERT\s+INTO\s+email_messages\b", re.IGNORECASE)
_WRITERS = {
    "apps/services/email_ingestion/email_ingestion/persist.py",
    "apps/services/gateway/gateway/routes/email/automation/drafting.py",
}


def test_only_two_modules_insert_a_mail_row():
    found = set()
    for path in (_ROOT / "apps/services").rglob("*.py"):
        rel = path.relative_to(_ROOT).as_posix()
        if "/tests/" in rel or path.name.startswith("test_"):
            continue
        if _INSERT.search(path.read_text(encoding="utf-8", errors="replace")):
            found.add(rel)
    assert found == _WRITERS, found


def test_only_persist_writes_the_label_set_of_the_provider():
    """Task 6640: ``email_messages.labels`` holds what the PROVIDER gave. The
    label learner compares each read with it, so a label write of Metorite
    there would teach a removal or an add that nobody made."""
    sql = re.compile(
        r"(?:UPDATE|INTO)\s+email_messages\b(.*?)(?:\bWHERE\b|\bVALUES\b|\Z)",
        re.DOTALL)
    found, seen = set(), 0
    for root in ("apps", "packages"):
        for path in (_ROOT / root).rglob("*.py"):
            rel = path.relative_to(_ROOT).as_posix()
            if "/tests/" in rel or ".venv" in rel or path.name.startswith("test_"):
                continue
            src = path.read_text(encoding="utf-8", errors="replace")
            if "email_messages" not in src:
                continue
            # Join the parts of a split string, so one statement is one text.
            for hit in sql.finditer(re.sub(r'"\s*\n\s*f?"', "", src)):
                seen += 1
                if re.search(r"(?<![:\w])labels\b", hit.group(1)):
                    found.add(rel)
    assert seen > 40, "the scan reads no statement"
    assert found == {"apps/services/email_ingestion/email_ingestion/persist.py"}


# ── (d) R8: a real database ─────────────────────────────────────────────────

_SNAPSHOT = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_URL = (_SNAPSHOT if _SNAPSHOT is not None
        else os.environ.get("TENANT_LADDER_DATABASE_URL", "")).strip()
_DB_GATE = pytest.mark.skipif(
    not _URL,
    reason="TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres "
           "with pgvector. A skip here is not a pass.")


@pytest.fixture(scope="module")
def private_db():
    """A copy of the H3 template: the whole ladder and the four tenancy
    phases, so `organization_id` and FORCE RLS are there as on production.
    The template build calls `owner_parity`, and the copy gets `mark_scratch`.
    The copy is dropped at the end."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

    admin_url = make_url(_URL)
    name = f"{admin_url.database}_dig1_{uuid.uuid4().hex[:8]}"
    _clone_promoted_database(admin_url, name)
    eng = create_engine(admin_url.set(database=name), future=True)
    try:
        yield SimpleNamespace(engine=eng)
    finally:
        eng.dispose()
        maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with maint.connect() as c:
            c.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": name})
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        maint.dispose()


def _tenant(db, provider: str) -> SimpleNamespace:
    from sqlalchemy import text

    with db.engine.begin() as conn:
        org = str(conn.execute(text(
            "INSERT INTO organization (slug, display_name) VALUES (:s, :s) "
            "RETURNING id"), {"s": f"dig1-{uuid.uuid4().hex[:10]}"}).scalar())
        aid = str(uuid.uuid4())
        conn.execute(text(
            "INSERT INTO email_accounts (id, user_id, provider, email_address, "
            " credentials_encrypted, organization_id) "
            "VALUES (:id, 'me@dig1.test', :p, :e, 'x', :org)"),
            {"id": aid, "org": org, "p": provider,
             "e": f"{uuid.uuid4().hex[:8]}@dig1.test"})
    return SimpleNamespace(org=org, account=aid)


def _counts(db, t) -> tuple[int, int]:
    from sqlalchemy import text

    with db.engine.connect() as c:
        rows = c.execute(text(
            "SELECT count(*) FROM email_messages WHERE account_id = :a"),
            {"a": t.account}).scalar()
        atts = c.execute(text(
            "SELECT count(*) FROM email_attachments a "
            "JOIN email_messages m ON m.id = a.message_id "
            "WHERE m.account_id = :a"), {"a": t.account}).scalar()
    return int(rows), int(atts)


@_DB_GATE
class TestTheRefusalOnARealDatabase:
    async def _upsert(self, db, t, msg, **kw) -> bool:
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        aeng = create_async_engine(db.engine.url.set(drivername="postgresql+asyncpg"))
        try:
            async with aeng.connect() as conn, conn.begin():
                await conn.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                                   {"o": t.org})
                return await upsert_message(conn, t.account, msg, **kw)
        finally:
            await aeng.dispose()

    @pytest.mark.parametrize("provider", sorted(_SHELLS))
    async def test_a_shell_writes_no_row(self, private_db, provider):
        t = _tenant(private_db, {"outlook": "microsoft"}.get(provider, provider))
        msg = _SHELLS[provider]()
        assert await self._upsert(private_db, t, msg, reclaim=True) is False
        assert _counts(private_db, t) == (0, 0)

    async def test_a_mail_with_only_an_attachment_inserts(self, private_db):
        t = _tenant(private_db, "gmail")
        msg = _gmail_shell(payload={"parts": [{
            "filename": "a.pdf", "mimeType": "application/pdf",
            "body": {"attachmentId": "att-1", "size": 10}}]})
        assert await self._upsert(private_db, t, msg) is True
        assert _counts(private_db, t) == (1, 1)

    async def test_a_normal_message_and_a_draft_still_insert(self, private_db):
        t = _tenant(private_db, "imap")
        mail = _parse_imap_raw_message(
            "From: a@b.test\r\nSubject: Hello\r\nMessage-ID: <m1@b.test>\r\n\r\nHi",
            "INBOX:1", [], "01-Dec-2026 10:00:00 +0000")
        assert mail is not None
        assert await self._upsert(private_db, t, mail) is True
        assert await self._upsert(private_db, t, _imap_draft()) is True
        assert await self._upsert(private_db, t, _body_only()) is True
        assert _counts(private_db, t) == (3, 0)
