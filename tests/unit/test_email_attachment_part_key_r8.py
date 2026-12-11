"""Task 5779: an email shows each attachment once.

The defect. Migration 88 made ``(message_id, provider_attachment_id)`` the
dedupe key of ``email_attachments``. Gmail gives a NEW ``attachmentId`` for the
same part on each ``messages.get``, so the key never matched, and each
re-fetch added a copy. Production held 402 extra rows in 14 days, and one file
had 26 copies.

The rule (R7):

* Each provider fills ``Attachment.provider_part_id`` with a stable id of the
  part: Gmail ``partId``, the IMAP part number, the Outlook attachment id.
* ``email_ingestion.persist`` holds the one upsert. It keys on the part, adopts
  a legacy row (NULL part id), and refreshes the download handle.
* Migration 660 adds the column and its partial unique index, and collapses
  the Gmail copies. The row that an insight points at stays.
* The email reader shows each ``(filename, size_bytes)`` once.

Mutation: key the upsert on ``provider_attachment_id`` again, and
``test_gmail_refetch_with_a_new_handle_keeps_one_row`` fails.

R8: a private database with the whole tenant ladder and FORCE RLS, on the
server that ``TENANT_LADDER_DATABASE_URL`` names. It is dropped at the end.
It SKIPS without that variable, and a skip is not a pass::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_attachment_part_key_r8.py -v -rs
"""
from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from email_ingestion.persist import (
    _ATTACHMENT_INSERT,
    ATTACHMENT_UPSERT_BY_ID,
    attachment_params,
)
from email_ingestion.providers.base import Attachment
from email_ingestion.providers.gmail import _collect_gmail_attachments
from email_ingestion.providers.imap import _parse_imap_raw_message
from email_ingestion.providers.outlook import _outlook_attachments

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = _ROOT / "infra" / "postgres" / "660_email_attachments_part_key.sql"


# ── The providers fill the part id ────────────────────────────────────────────


def _gmail_payload(handle: str) -> dict[str, Any]:
    return {
        "partId": "", "mimeType": "multipart/mixed", "parts": [
            {"partId": "0", "mimeType": "text/plain", "filename": "",
             "body": {"size": 5, "data": "aGVsbG8="}},
            {"partId": "1", "mimeType": "application/vnd.ms-excel",
             "filename": "model-comparison.xlsx",
             "headers": [{"name": "Content-Disposition",
                          "value": 'attachment; filename="model-comparison.xlsx"'}],
             "body": {"size": 23173, "attachmentId": handle}},
        ]}


def test_gmail_part_id_is_the_part_and_not_the_handle():
    first = _collect_gmail_attachments(_gmail_payload("ANGjdJ_one"), "m1")
    second = _collect_gmail_attachments(_gmail_payload("ANGjdJ_two"), "m1")
    assert [a.provider_part_id for a in first] == ["1"]
    assert [a.provider_part_id for a in second] == ["1"]
    assert first[0].provider_attachment_id != second[0].provider_attachment_id


def test_outlook_part_id_is_the_attachment_id():
    atts = _outlook_attachments({"attachments": [
        {"id": "AAMkATT1", "name": "a.pdf", "contentType": "application/pdf",
         "size": 10, "isInline": False},
        {"id": "AAMkLOGO", "name": "logo.png", "isInline": True},
    ]})
    assert [(a.provider_part_id, a.provider_attachment_id) for a in atts] == [
        ("AAMkATT1", "AAMkATT1")]


def test_imap_part_id_is_the_part_number():
    raw = (
        "From: a@b.test\r\nTo: c@d.test\r\nSubject: s\r\n"
        "Message-ID: <x@y>\r\nMIME-Version: 1.0\r\n"
        'Content-Type: multipart/mixed; boundary="B"\r\n\r\n'
        "--B\r\nContent-Type: text/plain\r\n\r\nhi\r\n"
        "--B\r\nContent-Type: application/pdf\r\n"
        'Content-Disposition: attachment; filename="a.pdf"\r\n'
        "Content-Transfer-Encoding: base64\r\n\r\nJVBERi0=\r\n--B--\r\n")
    msg = _parse_imap_raw_message(raw, "42", [], "")
    assert msg is not None
    assert [(a.provider_part_id, a.provider_attachment_id)
            for a in msg.attachments] == [("1", "1")]


def test_the_gateway_hydrate_uses_the_one_upsert():
    """The open route stores through ATTACHMENT_UPSERT_BY_ID, never its own
    INSERT (task 5779). A second INSERT would bring back the old key."""
    src = (_ROOT / "apps/services/gateway/gateway/routes/email/transport/"
           "messages.py").read_text(encoding="utf-8")
    assert "INSERT INTO email_attachments" not in src
    body = src[src.index("async def _insert_attachments"):]
    body = body[:body.index("\nasync def ", 1)]
    assert "ATTACHMENT_UPSERT_BY_ID" in body
    assert "attachment_params(att)" in body


def test_the_upsert_never_names_the_88_arbiter():
    """An arbiter on (message_id, provider_attachment_id) is the defect.
    The bare ON CONFLICT DO NOTHING takes a race on either index."""
    for sql in (_ATTACHMENT_INSERT, ATTACHMENT_UPSERT_BY_ID):
        assert "ON CONFLICT (message_id, provider_attachment_id)" not in sql
        assert re.search(r"ON CONFLICT DO NOTHING\s*$", sql)
        assert "provider_part_id" in sql


def test_params_strip_nul_and_carry_the_part():
    att = Attachment(id="x", filename="a\x00.pdf", mime_type="application/pdf",
                     size_bytes=3, provider_attachment_id="h\x00",
                     provider_part_id="1\x00")
    p = attachment_params(att)
    assert p["filename"] == "a.pdf"
    assert p["provider_attachment_id"] == "h"
    assert p["provider_part_id"] == "1"
    legacy = Attachment(id="x", filename="a", mime_type="m", size_bytes=1,
                        provider_attachment_id="h")
    assert attachment_params(legacy)["provider_part_id"] is None


def test_migration_keeps_the_88_index_and_runs_bound():
    sql = _MIGRATION.read_text(encoding="utf-8")
    assert "DROP INDEX" not in sql  # contract is a later release (R6)
    assert "ADD COLUMN IF NOT EXISTS provider_part_id" in sql
    assert "WHERE provider_part_id IS NOT NULL" in sql
    assert "set_config('app.tenant_id', org::text, true)" in sql
    assert "ac.provider = 'gmail'" in sql
    assert "UPDATE email_insights" in sql


# ── R8 ───────────────────────────────────────────────────────────────────────

_SNAPSHOT = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_URL = (_SNAPSHOT if _SNAPSHOT is not None
        else os.environ.get("TENANT_LADDER_DATABASE_URL", "")).strip()
_DB_GATE = pytest.mark.skipif(
    not _URL,
    reason="TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres "
           "with pgvector. A skip here is not a pass.")


@pytest.fixture(scope="module")
def private_db():
    """A copy of the H3 template (the ladder and the four tenancy phases, so
    organization_id and FORCE RLS are there as on production), with 660
    applied. The copy is dropped at the end."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

    admin_url = make_url(_URL)
    name = f"{admin_url.database}_att5779_{uuid.uuid4().hex[:8]}"
    _clone_promoted_database(admin_url, name)
    eng = create_engine(admin_url.set(database=name), future=True)
    db = SimpleNamespace(engine=eng, url=admin_url.set(database=name))
    _run_migration(db)
    try:
        yield db
    finally:
        eng.dispose()
        maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with maint.connect() as c:
            c.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": name})
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        maint.dispose()


def _run_migration(db, role: str | None = None) -> None:
    """Run 660 on a raw connection in autocommit, as the runner does. As
    *role*, only the collapse block runs: the DDL needs the owner."""
    sql = _MIGRATION.read_text(encoding="utf-8")
    if role:
        sql = sql[sql.index("DO $$"):]
    raw = db.engine.raw_connection()
    try:
        raw.driver_connection.autocommit = True
        cur = raw.cursor()
        if role:
            cur.execute(f'SET ROLE "{role}"')
        cur.execute(sql)
        if role:
            cur.execute("RESET ROLE")
    finally:
        # The pool hands this connection out again: an autocommit connection
        # would end each local tenant bind at once.
        raw.driver_connection.autocommit = False
        raw.close()


def _tenant(db, provider: str) -> SimpleNamespace:
    from sqlalchemy import text

    with db.engine.begin() as conn:
        org = str(conn.execute(text(
            "INSERT INTO organization (slug, display_name) VALUES (:s, :s) "
            "RETURNING id"), {"s": f"att-{uuid.uuid4().hex[:10]}"}).scalar())
        aid = str(uuid.uuid4())
        conn.execute(text(
            "INSERT INTO email_accounts (id, user_id, provider, email_address, "
            " credentials_encrypted, organization_id) "
            "VALUES (:id, 'me@att.test', :p, :e, 'x', :org)"),
            {"id": aid, "org": org, "p": provider,
             "e": f"{uuid.uuid4().hex[:8]}@att.test"})
    return SimpleNamespace(org=org, account=aid)


def _message(db, t) -> SimpleNamespace:
    from sqlalchemy import text

    pmid = f"pm-{uuid.uuid4().hex[:10]}"
    with db.engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                     {"o": t.org})
        mid = str(conn.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, "
            " folder, from_address, to_addresses, subject, body_text, snippet, "
            " received_at, organization_id) "
            "VALUES (:a, :p, 'inbox', '{\"email\": \"a@b.test\"}'::jsonb, "
            " '[]'::jsonb, 's', 'x', 'x', now(), :o) RETURNING id"),
            {"a": t.account, "p": pmid, "o": t.org}).scalar())
    return SimpleNamespace(id=mid, pmid=pmid, t=t)


def _att(handle: str, part: str | None, name: str = "model-comparison.xlsx",
         size: int = 23173) -> Attachment:
    return Attachment(id=handle, filename=name, mime_type="application/xlsx",
                      size_bytes=size, provider_attachment_id=handle,
                      provider_part_id=part)


def _sync_store(db, m, att: Attachment) -> None:
    """The statement that ``persist.upsert_message`` runs for each file."""
    from sqlalchemy import text

    with db.engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                     {"o": m.t.org})
        conn.execute(text(_ATTACHMENT_INSERT), {
            "account_id": m.t.account, "provider_id": m.pmid,
            **attachment_params(att)})


def _hydrate_store(db, m, att: Attachment) -> None:
    """The statement that the gateway's ``_insert_attachments`` runs."""
    from sqlalchemy import text

    with db.engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                     {"o": m.t.org})
        conn.execute(text(ATTACHMENT_UPSERT_BY_ID),
                     {"message_id": m.id, **attachment_params(att)})


def _legacy_row(db, m, handle: str, name: str = "model-comparison.xlsx",
                size: int = 23173, created: str = "now()") -> str:
    """A row as old code wrote it: no part id."""
    from sqlalchemy import text

    with db.engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                     {"o": m.t.org})
        return str(conn.execute(text(
            "INSERT INTO email_attachments (message_id, filename, mime_type, "
            " size_bytes, provider_attachment_id, storage_path, created_at, "
            " organization_id) "
            f"VALUES (:m, :f, 'application/xlsx', :s, :h, NULL, {created}, :o) "
            "RETURNING id"),
            {"m": m.id, "f": name, "s": size, "h": handle, "o": m.t.org}).scalar())


def _rows(db, m) -> list[Any]:
    from sqlalchemy import text

    with db.engine.connect() as c:
        return list(c.execute(text(
            "SELECT id::text AS id, filename, size_bytes, provider_attachment_id, "
            " provider_part_id FROM email_attachments WHERE message_id = :m "
            "ORDER BY filename, created_at, id"), {"m": m.id}))


@_DB_GATE
class TestUpsert:
    def test_gmail_refetch_with_a_new_handle_keeps_one_row(self, private_db):
        m = _message(private_db, _tenant(private_db, "gmail"))
        _sync_store(private_db, m, _att("ANGjdJ_one", "1"))
        _sync_store(private_db, m, _att("ANGjdJ_two", "1"))
        _hydrate_store(private_db, m, _att("ANGjdJ_three", "1"))
        rows = _rows(private_db, m)
        assert len(rows) == 1
        # The newest handle stays, so the download uses a fresh one.
        assert rows[0].provider_attachment_id == "ANGjdJ_three"
        assert rows[0].provider_part_id == "1"

    def test_a_legacy_row_is_adopted_and_gets_no_twin(self, private_db):
        m = _message(private_db, _tenant(private_db, "gmail"))
        old = _legacy_row(private_db, m, "ANGjdJ_old")
        _sync_store(private_db, m, _att("ANGjdJ_new", "1"))
        _sync_store(private_db, m, _att("ANGjdJ_newer", "1"))
        rows = _rows(private_db, m)
        assert [(r.id, r.provider_part_id, r.provider_attachment_id)
                for r in rows] == [(old, "1", "ANGjdJ_newer")]

    @pytest.mark.parametrize("provider,handle,part", [
        ("imap", "2", "2"), ("microsoft", "AAMkATT1", "AAMkATT1")])
    def test_imap_and_outlook_refetch_keep_one_row(self, private_db, provider,
                                                   handle, part):
        m = _message(private_db, _tenant(private_db, provider))
        legacy = _legacy_row(private_db, m, handle)
        _sync_store(private_db, m, _att(handle, part))
        _hydrate_store(private_db, m, _att(handle, part))
        rows = _rows(private_db, m)
        assert [(r.id, r.provider_part_id) for r in rows] == [(legacy, part)]

    @pytest.mark.parametrize("provider", ["imap", "microsoft"])
    def test_imap_and_outlook_new_handles_keep_one_row(self, private_db,
                                                       provider):
        """The task's case for each provider: one part, a new handle on each
        fetch, through both insert paths, gives ONE row with the newest."""
        m = _message(private_db, _tenant(private_db, provider))
        _sync_store(private_db, m, _att("H1", "P1"))
        _sync_store(private_db, m, _att("H2", "P1"))
        _hydrate_store(private_db, m, _att("H3", "P1"))
        assert [(r.provider_part_id, r.provider_attachment_id)
                for r in _rows(private_db, m)] == [("P1", "H3")]

    def test_an_inline_file_of_a_stored_imap_mail_adds_one_row(self, private_db):
        """Task 6040: the mail was stored before the import knew inline files.
        A new read of it keeps each row, its id and its file, and adds the
        inline file once."""
        def _part(name: str, how: str) -> str:
            return ("--B\r\nContent-Type: application/pdf\r\n"
                    f'Content-Disposition: {how}; filename="{name}"\r\n\r\n%PDF {name}\r\n')

        raw = ("From: a@b.test\r\nTo: c@d.test\r\nSubject: s\r\nMessage-ID: <x@y>\r\n"
               'Content-Type: multipart/mixed; boundary="B"\r\n\r\n'
               + _part("inline.pdf", "inline") + _part("a.pdf", "attachment")
               + _part("b.pdf", "attachment") + "--B--\r\n")
        msg = _parse_imap_raw_message(raw, "42", [], "")
        assert msg is not None and msg.has_attachments
        m = _message(private_db, _tenant(private_db, "imap"))
        for att in msg.attachments:
            if att.filename != "inline.pdf":
                _sync_store(private_db, m, att)
        old = {r.filename: (r.id, r.provider_part_id) for r in _rows(private_db, m)}
        assert {n: part for n, (_i, part) in old.items()} == {"a.pdf": "1", "b.pdf": "2"}
        for _ in range(2):
            for att in msg.attachments:
                _sync_store(private_db, m, att)
                _hydrate_store(private_db, m, att)
        rows = {r.filename: (r.id, r.provider_part_id) for r in _rows(private_db, m)}
        assert {n: rows[n] for n in old} == old
        assert len(_rows(private_db, m)) == 3
        assert rows["inline.pdf"][1] == "i1"

    @pytest.mark.parametrize("provider", ["gmail", "microsoft", "imap"])
    @pytest.mark.parametrize("store", ["sync", "hydrate"])
    @pytest.mark.parametrize("inline_only", [False, True])
    def test_an_inline_file_never_takes_an_old_row(
        self, private_db, provider, store, inline_only,
    ):
        """Task 6040. The row of an attachment is from before migration 660, so
        it has no part id. An inline file of the same name and size comes
        FIRST in the mail, and it took that row: a stored id then served other
        bytes. *inline_only* is the backfill with a list of inline files."""
        put = _sync_store if store == "sync" else _hydrate_store
        m = _message(private_db, _tenant(private_db, provider))
        old = _legacy_row(private_db, m, "old-handle", "scan.pdf", 3000)
        inline = _att("new-inline", "1", "scan.pdf", 3000)
        inline.inline = True
        files = [inline] if inline_only else [inline, _att("new-real", "2", "scan.pdf", 3000)]
        for _ in range(2):
            for att in files:
                put(private_db, m, att)
        rows = {r.id: (r.provider_part_id, r.provider_attachment_id)
                for r in _rows(private_db, m)}
        assert rows.pop(old) == ((None, "old-handle") if inline_only else ("2", "new-real"))
        assert list(rows.values()) == [("1", "new-inline")]

    @pytest.mark.parametrize("inline", [False, True])
    @pytest.mark.parametrize("old", [False, True])
    def test_a_file_with_no_part_id_never_adds_a_second_row(self, private_db, inline, old):
        """A Gmail mail that IS the file (a scanner, a fax gateway) has one
        part with no id, and each fetch gives a new handle. Five fetches once
        gave five rows, and a forward sent each copy to the outside person.
        *inline* is the row with no help of the provider."""
        m = _message(private_db, _tenant(private_db, "gmail"))
        if old:
            _legacy_row(private_db, m, "old-handle", "fax.pdf", 3000)
        for n in range(5):
            att = _att(f"handle-{n}", None, "fax.pdf", 3000)
            att.inline = inline
            (_sync_store if n % 2 else _hydrate_store)(private_db, m, att)
        [row] = _rows(private_db, m)
        assert (row.provider_part_id, row.provider_attachment_id) == (None, "handle-4")

    def test_the_gmail_mail_that_is_one_file_has_one_row(self, private_db):
        """The same through the parse of Gmail."""
        m = _message(private_db, _tenant(private_db, "gmail"))
        for n in range(3):
            for att in _collect_gmail_attachments({
                "partId": "", "mimeType": "application/pdf", "filename": "fax.pdf",
                "headers": [{"name": "Content-Disposition", "value": "inline"}],
                "body": {"size": 3000, "attachmentId": f"h{n}"},
            }, "m1"):
                _sync_store(private_db, m, att)
        assert [r.provider_attachment_id for r in _rows(private_db, m)] == ["h2"]

    @pytest.mark.parametrize("store", ["sync", "hydrate"])
    def test_every_file_of_the_three_providers_is_stored_once(self, private_db, store):
        """No file of a provider adds a row on a second fetch, inline or not."""
        raw = ("From: a@b.test\r\nMessage-ID: <x@y>\r\nSubject: s\r\n"
               'Content-Type: multipart/mixed; boundary="B"\r\n\r\n'
               + "".join("--B\r\nContent-Type: application/pdf\r\nContent-Disposition: "
                         f'{how}; filename="scan.pdf"\r\n\r\n%PDF\r\n'
                         for how in ("inline", "attachment", "inline")) + "--B--\r\n")

        def _imap(_n: int) -> list[Attachment]:
            msg = _parse_imap_raw_message(raw, "42", [], "")
            assert msg is not None
            return msg.attachments

        def _graph(_n: int) -> list[Attachment]:
            return _outlook_attachments({"attachments": [
                {"id": f"A{k}", "name": "scan.pdf", "contentType": "application/pdf",
                 "size": 5, "isInline": k != 1} for k in range(3)]})

        def _gmail(n: int) -> list[Attachment]:
            return _collect_gmail_attachments({"partId": "", "mimeType": "multipart/mixed", "parts": [
                {"partId": f"{k}", "mimeType": "application/pdf", "filename": "scan.pdf",
                 "headers": [{"name": "Content-Disposition",
                              "value": "attachment" if k == 1 else "inline"}],
                 "body": {"size": 5, "attachmentId": f"h{k}-{n}"}} for k in range(3)]}, "m1")

        put = _sync_store if store == "sync" else _hydrate_store
        for provider, files in (("imap", _imap), ("microsoft", _graph), ("gmail", _gmail)):
            m = _message(private_db, _tenant(private_db, provider))
            for n in range(3):
                for att in files(n):
                    put(private_db, m, att)
            rows = _rows(private_db, m)
            assert len(rows) == 3 and len({r.provider_part_id for r in rows}) == 3, provider

    def test_an_inline_file_keeps_the_old_row_of_its_own_handle(self, private_db):
        """Outlook gives one stable id, so the same handle is the same file."""
        m = _message(private_db, _tenant(private_db, "microsoft"))
        old = _legacy_row(private_db, m, "AAMk1", "scan.pdf", 3000)
        att = _att("AAMk1", "AAMk1", "scan.pdf", 3000)
        att.inline = True
        _sync_store(private_db, m, att)
        assert [(r.id, r.provider_part_id) for r in _rows(private_db, m)] == [(old, "AAMk1")]

    def test_two_real_files_stay_two_rows(self, private_db):
        m = _message(private_db, _tenant(private_db, "gmail"))
        for _ in range(2):
            _sync_store(private_db, m, _att(uuid.uuid4().hex, "1", "a.pdf", 10))
            _sync_store(private_db, m, _att(uuid.uuid4().hex, "2", "a.pdf", 10))
            _sync_store(private_db, m, _att(uuid.uuid4().hex, "3", "b.pdf", 10))
        assert sorted((r.filename, r.provider_part_id)
                      for r in _rows(private_db, m)) == [
            ("a.pdf", "1"), ("a.pdf", "2"), ("b.pdf", "3")]

    def test_no_part_id_falls_back_to_the_handle(self, private_db):
        m = _message(private_db, _tenant(private_db, "gmail"))
        _sync_store(private_db, m, _att("h1", None))
        _sync_store(private_db, m, _att("h1", None))
        assert len(_rows(private_db, m)) == 1

    def test_a_missing_message_inserts_nothing(self, private_db):
        t = _tenant(private_db, "gmail")
        ghost = SimpleNamespace(id=str(uuid.uuid4()), pmid="nope", t=t)
        _sync_store(private_db, ghost, _att("h", "1"))
        assert _rows(private_db, ghost) == []


def _insight(db, m, attachment_id: str) -> str:
    from sqlalchemy import text

    with db.engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                     {"o": m.t.org})
        return str(conn.execute(text(
            "INSERT INTO email_insights (organization_id, account_id, message_id, "
            " attachment_id, domain, fact_type, title, quote, confidence, "
            " extractor_version, dedupe_key) "
            "VALUES (:o, :a, :m, :att, 'finance', 'invoice', 't', 'q', 0.9, 'v1', :k) "
            "RETURNING id"),
            {"o": m.t.org, "a": m.t.account, "m": m.id, "att": attachment_id,
             "k": uuid.uuid4().hex}).scalar())


def _insight_target(db, iid: str) -> str | None:
    from sqlalchemy import text

    with db.engine.connect() as c:
        v = c.execute(text("SELECT attachment_id::text FROM email_insights "
                           "WHERE id = :i"), {"i": iid}).scalar()
    return v


@_DB_GATE
class TestMigrationCollapse:
    def test_keeps_the_insight_row_and_the_newest_handle(self, private_db):
        db = private_db
        m = _message(db, _tenant(db, "gmail"))
        _legacy_row(db, m, "ANGjdJ_a", created="now() - interval '3 hours'")
        mid_row = _legacy_row(db, m, "ANGjdJ_b", created="now() - interval '2 hours'")
        _legacy_row(db, m, "ANGjdJ_c", created="now() - interval '1 hour'")
        other = _legacy_row(db, m, "ANGjdJ_d", name="other.pdf", size=5)
        on_copy = _insight(db, m, _legacy_row(
            db, m, "ANGjdJ_e", created="now() - interval '30 minutes'"))
        on_kept = _insight(db, m, mid_row)

        _run_migration(db)

        rows = _rows(db, m)
        assert [(r.id, r.provider_attachment_id) for r in rows] == [
            (mid_row, "ANGjdJ_e"), (other, "ANGjdJ_d")]
        # The fact on a deleted copy moved, and was not cascaded away.
        assert _insight_target(db, on_kept) == mid_row
        assert _insight_target(db, on_copy) == mid_row

        _run_migration(db)  # idempotent
        assert [r.id for r in _rows(db, m)] == [mid_row, other]

    def test_keeps_the_oldest_with_no_insight(self, private_db):
        db = private_db
        m = _message(db, _tenant(db, "gmail"))
        oldest = _legacy_row(db, m, "h1", created="now() - interval '2 days'")
        for i in range(25):
            _legacy_row(db, m, f"h2-{i}")
        _run_migration(db)
        assert [r.id for r in _rows(db, m)] == [oldest]

    def test_outlook_twins_are_two_real_files(self, private_db):
        db = private_db
        m = _message(db, _tenant(db, "microsoft"))
        a = _legacy_row(db, m, "AAMk1", name="scan.pdf", size=9)
        b = _legacy_row(db, m, "AAMk2", name="scan.pdf", size=9)
        _run_migration(db)
        assert sorted(r.id for r in _rows(db, m)) == sorted([a, b])

    def test_runs_bound_for_a_role_that_rls_binds(self, private_db):
        """A role with no BYPASSRLS sees rows only through the tenant bind,
        as the owner does on Cloud SQL."""
        from sqlalchemy import text

        from tests.unit.r8_roles import member_of

        db = private_db
        m = _message(db, _tenant(db, "gmail"))
        keep = _legacy_row(db, m, "r1", created="now() - interval '1 day'")
        _legacy_row(db, m, "r2")
        role = f"att_rls_{uuid.uuid4().hex[:6]}"
        with db.engine.begin() as conn:
            conn.execute(text(f'CREATE ROLE "{role}" NOSUPERUSER NOBYPASSRLS'))
            conn.execute(text(
                f'GRANT SELECT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "{role}"'))
            conn.execute(text(f'GRANT TEMPORARY ON DATABASE "{db.url.database}" TO "{role}"'))
        try:
            with member_of(db.engine, role):
                _run_migration(db, role=role)
        finally:
            with db.engine.begin() as conn:
                conn.execute(text(
                    f'REVOKE ALL ON ALL TABLES IN SCHEMA public FROM "{role}"'))
                conn.execute(text(
                    f'REVOKE TEMPORARY ON DATABASE "{db.url.database}" FROM "{role}"'))
                conn.execute(text(f'DROP ROLE IF EXISTS "{role}"'))
        assert [r.id for r in _rows(db, m)] == [keep]


@_DB_GATE
class TestReadGuard:
    async def test_the_reader_shows_each_file_once(self, private_db):
        from gateway.routes.email.core import (
            _fetch_attachments,
            _fetch_attachments_batch,
        )
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        db = private_db
        m = _message(db, _tenant(db, "gmail"))
        first = _legacy_row(db, m, "g1", created="now() - interval '1 hour'")
        _legacy_row(db, m, "g2")
        _legacy_row(db, m, "g3", name="b.pdf", size=1)
        eng = create_async_engine(db.url.render_as_string(hide_password=False))
        try:
            async with eng.connect() as conn:
                one = await _fetch_attachments(conn, m.id)
                many = await _fetch_attachments_batch(conn, [m.id])
                n = (await conn.execute(text(
                    "SELECT count(*) FROM email_attachments WHERE message_id = :m"),
                    {"m": m.id})).scalar()
        finally:
            await eng.dispose()
        assert n == 3
        assert [a.filename for a in one] == ["b.pdf", "model-comparison.xlsx"]
        assert one[1].id == first  # the oldest copy is the one shown
        assert [a.id for a in many[m.id]] == [a.id for a in one]

    async def test_the_reader_keeps_two_real_outlook_files(self, private_db):
        """The guard is for Gmail only. An Outlook mail can hold two real
        files with one name and one size (review P2), and the reader shows
        both."""
        from gateway.routes.email.core import (
            _fetch_attachments,
            _fetch_attachments_batch,
        )
        from sqlalchemy.ext.asyncio import create_async_engine

        db = private_db
        m = _message(db, _tenant(db, "microsoft"))
        a = _legacy_row(db, m, "AAMk1", name="scan.pdf", size=9)
        b = _legacy_row(db, m, "AAMk2", name="scan.pdf", size=9)
        eng = create_async_engine(db.url.render_as_string(hide_password=False))
        try:
            async with eng.connect() as conn:
                one = await _fetch_attachments(conn, m.id)
                many = await _fetch_attachments_batch(conn, [m.id])
        finally:
            await eng.dispose()
        assert sorted(x.id for x in one) == sorted([a, b])
        assert sorted(x.id for x in many[m.id]) == sorted([a, b])

    @pytest.mark.parametrize("folder", ["inbox", "drafts"])
    @pytest.mark.parametrize("attached_first", [True, False])
    async def test_an_inline_and_an_attached_file_both_show(
        self, private_db, attached_first, folder,
    ):
        """Task 6040: one name, size and type, and one instant. The reader
        showed one of the two at random. A copy with no part id still hides. A
        draft keeps one row, because an edit can move its file to another part."""
        from gateway.routes.email.core import (
            _fetch_attachments,
            _fetch_attachments_batch,
        )
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        db = private_db
        m = _message(db, _tenant(db, "gmail"))
        for part in ("1", "2") if attached_first else ("2", "1"):
            _sync_store(db, m, _att(f"h{part}", part))
        _legacy_row(db, m, "copy")
        with db.engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": m.t.org})
            c.execute(text("UPDATE email_messages SET folder = :f WHERE id = :m"),
                      {"f": folder, "m": m.id})
            c.execute(text("UPDATE email_attachments SET created_at = now() - CASE WHEN "
                           "provider_part_id IS NULL THEN interval '0' ELSE interval '1 hour' "
                           "END WHERE message_id = :m"), {"m": m.id})
        parts = {r.id: r.provider_part_id for r in _rows(db, m)}
        eng = create_async_engine(db.url.render_as_string(hide_password=False))
        try:
            async with eng.connect() as conn:
                one = await _fetch_attachments(conn, m.id)
                many = await _fetch_attachments_batch(conn, [m.id])
        finally:
            await eng.dispose()
        for got in (one, many[m.id]):
            if folder == "drafts":
                assert len(got) == 1
            else:
                assert sorted(parts[a.id] for a in got) == ["1", "2"]
