"""DIG-7a (task 5258): the database refuses an empty mail row (R8).

The rule (``email_app_master_plan.md`` §24.4, §24.9c, R7). The CHECK
constraint ``email_messages_not_empty_shell`` refuses a row of
``email_messages`` that is empty in every field. It is never stricter than
``persist.refusal_class``, the one definition of an empty shell (DIG-1). It
passes a row whose id has the EWS form (exemption E), because Postgres checks
the CHECK on each later UPDATE of a row, and 8 such stubs stay on production.
The migration adds the CHECK ``NOT VALID``. It runs no VALIDATE.

Each case maps to one item of §24.9c:

(a) the CHECK is there, not validated, and a second run of the file changes
    nothing;
(b) a raw INSERT of a shell raises for a Gmail, an IMAP and a Graph REST id;
(c) parity: the raw INSERT passes exactly when ``refusal_class`` keeps the
    message, for each case of DIG-1 and each single field;
(d) an EWS stub inserts, and the state write of task 5248 updates it;
(e) a shell that is not in E, planted under the CHECK, makes an UPDATE of an
    unrelated column raise (the hazard);
(f) VALIDATE passes with only E shells, and fails with the planted shell;
(g) the drafting upsert of an empty draft passes;
(h) (b), (c) and (d) run again as a role that FORCE RLS binds;
(i) the repair (e) of the file deletes an unlinked shell outside E, in the
    shape of the gate row of 2026-12-06, and keeps a linked shell, a shell in
    E and a real mail.

The file finds the migration by its CONTENT, never by its number (R1).
``triggers_off`` does not switch off a CHECK, so this file does not use it.

Mutation: make the CHECK stricter than the seam (drop a term), and a case of
(c) fails. Drop the term E, and (d) fails. Drop ``NOT VALID``, and (a) fails.
Drop the link guard of the repair, and (e) and (i) fail.
"""
from __future__ import annotations

import os
import uuid
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from email_ingestion.persist import (
    _INSERT,
    _message_params,
    refusal_class,
    upsert_message,
)
from email_ingestion.providers.base import Attachment, EmailAddress, EmailMessage
from email_ingestion.providers.gmail import _deleted_marker
from email_ingestion.providers.outlook import OutlookProvider

from tests.unit.test_email_persist_refuse import (
    _body_only,
    _gmail_draft,
    _gmail_shell,
    _imap_draft,
    _imap_shell,
    _outlook_draft,
    _outlook_shell,
    _run_inbound,
)

_ROOT = Path(__file__).resolve().parents[2]
_NAME = "email_messages_not_empty_shell"


def _migration() -> Path:
    """The one migration that adds the CHECK, found by its content (R1)."""
    found = [p for p in sorted((_ROOT / "infra/postgres").glob("*.sql"))
             if f"ADD CONSTRAINT {_NAME}" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0]


def _pid(kind: str) -> str:
    h = uuid.uuid4().hex[:12]
    return {
        "gmail": f"18c{h}",
        "imap": f"INBOX/Sub:{int(h[:6], 16)}",
        "rest": f"AAMk{h}-a_b=",
        "ews": f"AAMk{h}/a+b=",
    }[kind]


def _bare(**fields: Any) -> EmailMessage:
    msg = EmailMessage(provider_message_id=_pid("gmail"), thread_id=None, folder="INBOX")
    for k, v in fields.items():
        setattr(msg, k, v)
    return msg


# ── no database: the attachment bind (N4) ───────────────────────────────────


def test_an_attachment_list_binds_has_attachments_true():
    """The CHECK reads only ``has_attachments``. The seam keeps a mail with
    only an attachment list, so the bind must say true for it."""
    att = Attachment(id="a1", filename="a.pdf", mime_type="application/pdf",
                     size_bytes=1, provider_attachment_id="att-1")
    msg = _bare(attachments=[att])
    assert msg.has_attachments is False
    assert refusal_class(msg) is None
    assert _message_params("acct", msg)["has_attachments"] is True
    assert _message_params("acct", _bare())["has_attachments"] is False
    assert _message_params("acct", _bare(has_attachments=True))["has_attachments"] is True


def test_the_migration_is_expand_only():
    """No VALIDATE, no UPDATE, no trigger, and NOT VALID (§24.9c). The one
    row write is the repair (e) of the file: a DELETE of `email_messages`."""
    sql = _migration().read_text(encoding="utf-8")
    body = "\n".join(line for line in sql.splitlines()
                     if not line.lstrip().startswith("--"))
    upper = body.upper()
    assert "NOT VALID" in upper
    for word in ("VALIDATE CONSTRAINT", "UPDATE ", "INSERT ", "TRUNCATE",
                 "CREATE TRIGGER", "CREATE POLICY", "GRANT "):
        assert word not in upper, word
    assert upper.count("DELETE FROM") == 1
    assert "DELETE FROM EMAIL_MESSAGES D WHERE D.ID IN (SELECT M.ID" in upper
    assert "SET lock_timeout" in body


def _terms(sql: str) -> list[str]:
    import re

    sql = re.sub(r"\bm\.", "", sql)
    return [re.sub(r"\s+", " ", t).strip() for t in re.split(r"\bOR\b", sql)]


def test_the_repair_reads_the_check_body_term_for_term():
    """F5 of the verify of 2026-12-06: the repair (e) holds a second copy of
    the CHECK body. A drift would delete a row that the CHECK keeps."""
    import re

    sql = _migration().read_text(encoding="utf-8")
    check = re.search(r"CHECK \((.*?)\) NOT VALID", sql, re.S).group(1)
    check_terms = _terms(check)
    e_term = check_terms.pop()            # E is the last term of the CHECK
    assert "provider_message_id" in e_term
    repair = re.search(r"WHERE \((.*?)\) IS NOT TRUE\s+AND \((.*?)\) IS FALSE",
                       sql, re.S)
    assert _terms(repair.group(1)) == check_terms
    assert _terms("(" + repair.group(2) + ")") == [e_term]


# ── R8: a real database ─────────────────────────────────────────────────────

_SNAPSHOT = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_URL = (_SNAPSHOT if _SNAPSHOT is not None
        else os.environ.get("TENANT_LADDER_DATABASE_URL", "")).strip()
_DB_GATE = pytest.mark.skipif(
    not _URL,
    reason="TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres "
           "with pgvector. A skip here is not a pass.")


@pytest.fixture(scope="module")
def private_db():
    """A copy of the H3 template: the whole ladder, migration 645 and the
    four tenancy phases, so ``organization_id`` and FORCE RLS are there as on
    production. The template build calls ``owner_parity``, and the copy gets
    ``mark_scratch``. One role with no BYPASSRLS stands for the gateway. The
    copy and the role are dropped at the end."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

    admin_url = make_url(_URL)
    name = f"{admin_url.database}_dig7a_{uuid.uuid4().hex[:8]}"
    role = f"dig7a_rls_{uuid.uuid4().hex[:8]}"
    _clone_promoted_database(admin_url, name)
    eng = create_engine(admin_url.set(database=name), future=True)
    try:
        with eng.begin() as conn:
            conn.execute(text(f'CREATE ROLE "{role}" NOSUPERUSER NOBYPASSRLS'))
            conn.execute(text(f'GRANT USAGE ON SCHEMA public TO "{role}"'))
            conn.execute(text(
                f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public '
                f'TO "{role}"'))
            conn.execute(text(
                f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "{role}"'))
            conn.execute(text(f'GRANT "{role}" TO CURRENT_USER'))
        yield SimpleNamespace(engine=eng, role=role)
    finally:
        eng.dispose()
        maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with maint.connect() as c:
            c.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": name})
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
            c.execute(text(f'DROP ROLE IF EXISTS "{role}"'))
        maint.dispose()


def _tenant(db, provider: str = "gmail") -> SimpleNamespace:
    from sqlalchemy import text

    with db.engine.begin() as conn:
        org = str(conn.execute(text(
            "INSERT INTO organization (slug, display_name) VALUES (:s, :s) "
            "RETURNING id"), {"s": f"dig7a-{uuid.uuid4().hex[:10]}"}).scalar())
        aid = str(uuid.uuid4())
        conn.execute(text(
            "INSERT INTO email_accounts (id, user_id, provider, email_address, "
            " credentials_encrypted, organization_id) "
            "VALUES (:id, 'me@dig7a.test', :p, :e, 'x', :org)"),
            {"id": aid, "org": org, "p": provider,
             "e": f"{uuid.uuid4().hex[:8]}@dig7a.test"})
    return SimpleNamespace(org=org, account=aid)


@contextmanager
def _bound(db, t, role: str | None):
    """One transaction with the tenant of *t* bound, as *role* when given.
    The caller commits by leaving the block. An error rolls it back."""
    from sqlalchemy import text

    with db.engine.begin() as conn:
        if role:
            conn.execute(text(f'SET LOCAL ROLE "{role}"'))
        conn.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": t.org})
        yield conn


def _is_shell_violation(exc: BaseException) -> bool:
    import psycopg

    orig = getattr(exc, "orig", exc)
    return (isinstance(orig, psycopg.errors.CheckViolation)
            and getattr(orig.diag, "constraint_name", None) == _NAME)


def _insert_msg(db, t, msg, role: str | None = None) -> bool:
    """The raw INSERT of the seam with its own binds, past ``refusal_class``
    on purpose. True when the row went in, False when the CHECK refused it."""
    from sqlalchemy import exc, text

    try:
        with _bound(db, t, role) as conn:
            conn.execute(text(_INSERT), _message_params(t.account, msg))
        return True
    except exc.IntegrityError as e:
        assert _is_shell_violation(e), e
        return False


def _insert_shell(db, t, pmid: str, role: str | None = None) -> bool:
    """A raw INSERT of an empty shell, in the shape of the incident."""
    from sqlalchemy import exc, text

    try:
        with _bound(db, t, role) as conn:
            conn.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, folder, "
                " from_address, to_addresses, subject) "
                "VALUES (:a, :p, 'inbox', '{\"name\": \"\", \"email\": \"\"}'::jsonb, "
                " '[]'::jsonb, '(no subject)')"), {"a": t.account, "p": pmid})
        return True
    except exc.IntegrityError as e:
        assert _is_shell_violation(e), e
        return False


def _constraint(db) -> tuple:
    from sqlalchemy import text

    with db.engine.connect() as c:
        return tuple(c.execute(text(
            "SELECT oid, convalidated, pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conrelid = 'email_messages'::regclass AND conname = :n"),
            {"n": _NAME}).one())


def _constraint_exists(db) -> bool:
    from sqlalchemy import text

    with db.engine.connect() as c:
        return c.execute(text(
            "SELECT 1 FROM pg_constraint WHERE conrelid = 'email_messages'::regclass "
            "AND conname = :n"), {"n": _NAME}).first() is not None


def _link(db, t, pmid: str) -> None:
    """A soft link to the row: Reply Zero's ``email_thread_status``."""
    from sqlalchemy import text

    with _bound(db, t, None) as conn:
        conn.execute(text(
            "INSERT INTO email_thread_status (account_id, thread_id, status, "
            " last_message_id) SELECT :a, :th, 'FYI', id FROM email_messages "
            "WHERE account_id = :a AND provider_message_id = :p"),
            {"a": t.account, "th": f"th-{uuid.uuid4().hex[:8]}", "p": pmid})


def _present(db, t, pmid: str) -> bool:
    from sqlalchemy import text

    with _bound(db, t, None) as conn:
        return conn.execute(text(
            "SELECT 1 FROM email_messages WHERE account_id = :a "
            "AND provider_message_id = :p"),
            {"a": t.account, "p": pmid}).first() is not None


def _gate(db) -> dict[str, tuple[int, int, int]]:
    """The merge-gate read of §24.14, taken from the spec text, as the table
    owner (it bypasses RLS, as the production read must)."""
    import re

    from sqlalchemy import text

    spec = (_ROOT / "project-docs/specs/email_app_master_plan.md").read_text(
        encoding="utf-8")
    part = spec[spec.index("### 24.14 Verify commands of DIG-7"):]
    sql = re.search(r"```sql\n(.*?)```", part, re.S).group(1)
    with db.engine.connect() as c:
        return {r[0]: (r[1], r[2], r[3]) for r in c.execute(text(sql))}


def _delta(after, before, provider: str) -> tuple[int, ...]:
    a, b = after.get(provider, (0, 0, 0)), before.get(provider, (0, 0, 0))
    return tuple(x - y for x, y in zip(a, b, strict=True))


def _run_file(db) -> None:
    raw = db.engine.raw_connection()
    try:
        cur = raw.cursor()
        cur.execute(_migration().read_text(encoding="utf-8"))
        raw.commit()
    finally:
        raw.close()


def _roles(db) -> list[str | None]:
    return [None, db.role]


# The messages of the parity matrix: each case of §24.9a item 4, each single
# field of the DIG-1 predicate, and each shell of a parser.
def _matrix(monkeypatch) -> dict[str, EmailMessage]:
    out: dict[str, EmailMessage] = {
        "gmail_draft": _gmail_draft(),
        "imap_draft": _imap_draft(),
        "outlook_draft_no_date": replace(_outlook_draft(), received_at=None,
                                         received_at_estimated=False),
        "inbound_no_message_id": _run_inbound(
            monkeypatch, b"To: member@company.test\r\n\r\n", mail_from=""),
        "body_only": _body_only(),
        "gmail_deleted_marker": _deleted_marker(_pid("gmail")),
        "attachment_only_parsed": _gmail_shell(payload={"parts": [{
            "filename": "plan.pdf", "mimeType": "application/pdf",
            "body": {"attachmentId": "att-1", "size": 10}}]}),
        "gmail_shell": _gmail_shell(),
        "imap_shell": _imap_shell(),
        "outlook_shell": _outlook_shell(),
        "bare": _bare(),
        "sender_with_no_address": _bare(from_address=EmailAddress(name="Bob", email="")),
        "recipient_with_no_address": _bare(
            to_addresses=[EmailAddress(name="Bob", email="")]),
        "subject_no_subject": _bare(subject="(no subject)"),
    }
    singles: dict[str, Any] = {
        "received_at": datetime(2026, 12, 1, tzinfo=UTC),
        "internet_message_id": "<m@x>",
        "from_address": EmailAddress(name="", email="a@b.test"),
        "subject": "Hello",
        "body_text": "x",
        "body_html": "<p>x</p>",
        "snippet": "x",
        "to_addresses": [EmailAddress(name="", email="to@b.test")],
        "cc_addresses": [EmailAddress(name="", email="cc@b.test")],
        "bcc_addresses": [EmailAddress(name="", email="bcc@b.test")],
        "attachments": [Attachment(id="a1", filename="a.pdf", mime_type="x/y",
                                   size_bytes=1, provider_attachment_id="att-1")],
        "has_attachments": True,
    }
    for field, value in singles.items():
        out[f"only_{field}"] = _bare(**{field: value})
    for name, msg in out.items():
        # Each row gets its own id, never in E, so the CHECK body decides.
        msg.provider_message_id = _pid("gmail")
        assert getattr(msg, "update_only", False) is False, name
    return out


@_DB_GATE
class TestTheCheckOnARealDatabase:
    def test_a_the_check_is_there_and_not_validated(self, private_db):
        oid, valid, definition = _constraint(private_db)
        assert valid is False
        assert "NOT VALID" in definition
        _run_file(private_db)
        assert _constraint(private_db) == (oid, valid, definition)

    @pytest.mark.parametrize("kind", ["gmail", "imap", "rest"])
    @pytest.mark.parametrize("bound", [False, True])
    def test_b_a_raw_shell_raises(self, private_db, kind, bound):
        t = _tenant(private_db)
        role = private_db.role if bound else None
        assert _insert_shell(private_db, t, _pid(kind), role) is False

    @pytest.mark.parametrize("bound", [False, True])
    def test_c_the_check_keeps_each_row_the_seam_keeps(self, private_db, monkeypatch,
                                                       bound):
        t = _tenant(private_db)
        role = private_db.role if bound else None
        wrong = {}
        for name, msg in _matrix(monkeypatch).items():
            kept = refusal_class(msg) is None
            inserted = _insert_msg(private_db, t, msg, role)
            if inserted != kept:
                wrong[name] = (kept, inserted)
        assert wrong == {}, "(seam keeps, database inserts) differ: " + repr(wrong)

    @pytest.mark.parametrize("bound", [False, True])
    async def test_d_an_ews_stub_inserts_and_takes_its_state_write(self, private_db,
                                                                   bound):
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        t = _tenant(private_db, "microsoft")
        role = private_db.role if bound else None
        pmid = _pid("ews")
        assert _insert_shell(private_db, t, pmid, role) is True
        stub = OutlookProvider({"access_token": "x", "refresh_token": "y"}
                               )._parse_graph_message({"id": pmid, "isRead": True})
        assert stub.update_only is True
        aeng = create_async_engine(
            private_db.engine.url.set(drivername="postgresql+asyncpg"))
        try:
            async with aeng.connect() as conn, conn.begin():
                if role:
                    await conn.execute(text(f'SET LOCAL ROLE "{role}"'))
                await conn.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                                   {"o": t.org})
                assert await upsert_message(conn, t.account, stub, reclaim=True) is True
        finally:
            await aeng.dispose()
        with private_db.engine.connect() as c:
            assert c.execute(text(
                "SELECT is_read FROM email_messages WHERE account_id = :a "
                "AND provider_message_id = :p"), {"a": t.account, "p": pmid}).scalar() is True

    def test_e_f_a_planted_shell_breaks_an_update_and_the_validate(self, private_db):
        from sqlalchemy import exc, text

        db = private_db
        t = _tenant(db, "microsoft")
        assert _insert_shell(db, t, _pid("ews")) is True
        # (f) With only shells in E, VALIDATE passes. It rolls back, so the
        # CHECK stays NOT VALID for the other cases.
        with db.engine.connect() as c, c.begin() as tx:
            c.execute(text(f"ALTER TABLE email_messages VALIDATE CONSTRAINT {_NAME}"))
            tx.rollback()
        assert _constraint(db)[1] is False

        # (e) Plant an old shell that is not in E: drop the CHECK (the table
        # owner runs it), insert, and run the file again. A link keeps the
        # shell through the repair (e) of the file.
        planted = _pid("gmail")
        with db.engine.begin() as c:
            c.execute(text(f"ALTER TABLE email_messages DROP CONSTRAINT {_NAME}"))
        assert _insert_shell(db, t, planted) is True
        _link(db, t, planted)
        _run_file(db)
        assert _present(db, t, planted)
        assert _constraint(db)[1] is False
        try:
            with pytest.raises(exc.IntegrityError) as caught, \
                    _bound(db, t, None) as conn:
                conn.execute(text(
                    "UPDATE email_messages SET is_read = true "
                    "WHERE account_id = :a AND provider_message_id = :p"),
                    {"a": t.account, "p": planted})
            assert _is_shell_violation(caught.value)
            # (f) With the planted shell, VALIDATE fails.
            with pytest.raises(exc.IntegrityError) as caught, db.engine.begin() as c:
                c.execute(text(
                    f"ALTER TABLE email_messages VALIDATE CONSTRAINT {_NAME}"))
            assert _is_shell_violation(caught.value)
        finally:
            with _bound(db, t, None) as conn:
                conn.execute(text(
                    "DELETE FROM email_thread_status WHERE account_id = :a"),
                    {"a": t.account})
                conn.execute(text(
                    "DELETE FROM email_messages WHERE account_id = :a "
                    "AND provider_message_id = :p"), {"a": t.account, "p": planted})
        assert _constraint(db)[1] is False

    def test_i_the_repair_deletes_an_unlinked_shell_outside_e_only(self, private_db):
        """The repair (e) of the file, in the shape of the gate row of
        2026-12-06: a Microsoft inbox shell with a Graph id and no link goes.
        A linked shell, a shell in E and a real mail stay. A second run
        deletes nothing."""
        from sqlalchemy import text

        db = private_db
        t = _tenant(db, "microsoft")
        graph = "AAMkAD" + uuid.uuid4().hex * 4        # no '/', '+' or ':'
        linked = "AAMkAD" + uuid.uuid4().hex * 4
        in_e = _pid("ews")
        real = _pid("gmail")
        before = _gate(db)
        with db.engine.begin() as c:
            c.execute(text(f"ALTER TABLE email_messages DROP CONSTRAINT {_NAME}"))
        try:
            for pmid in (graph, linked, in_e):
                assert _insert_shell(db, t, pmid) is True
            with _bound(db, t, None) as conn:
                conn.execute(text(
                    "INSERT INTO email_messages (account_id, provider_message_id, "
                    " folder, from_address, to_addresses, subject) "
                    "VALUES (:a, :p, 'inbox', '{\"name\": \"\", \"email\": "
                    "\"a@b.test\"}'::jsonb, '[]'::jsonb, '(no subject)')"),
                    {"a": t.account, "p": real})
            _link(db, t, linked)
            # The gate read sees what the repair will do: one row it keeps
            # (it stops the merge), one row it deletes, and one row in E.
            assert _delta(_gate(db), before, "microsoft") == (1, 1, 1)
            _run_file(db)
            assert [_present(db, t, p) for p in (graph, linked, in_e, real)] \
                == [False, True, True, True]
            assert _delta(_gate(db), before, "microsoft") == (1, 0, 1)
            _run_file(db)  # a second run deletes nothing
            assert [_present(db, t, p) for p in (graph, linked, in_e, real)] \
                == [False, True, True, True]
            assert _constraint(db)[1] is False
        finally:
            with _bound(db, t, None) as conn:
                conn.execute(text(
                    "DELETE FROM email_thread_status WHERE account_id = :a"),
                    {"a": t.account})
                conn.execute(text(
                    "DELETE FROM email_messages WHERE account_id = :a"),
                    {"a": t.account})
            if not _constraint_exists(db):
                _run_file(db)
        assert _constraint(db)[1] is False

    def test_j_the_repair_runs_per_organization_with_no_bypass(self, private_db):
        """The repair under FORCE RLS as a role with no BYPASSRLS: with no
        tenant bound it sees no row, so the loop over organizations deletes
        the shell. The CHECK is there, so the second block does nothing."""
        from sqlalchemy import text

        db = private_db
        t = _tenant(db, "microsoft")
        graph = "AAMkAD" + uuid.uuid4().hex * 4
        with db.engine.begin() as c:
            c.execute(text(f"ALTER TABLE email_messages DROP CONSTRAINT {_NAME}"))
        try:
            assert _insert_shell(db, t, graph) is True
        finally:
            # Put the CHECK back NOT VALID with the shell still in place.
            sql = _migration().read_text(encoding="utf-8")
            add = sql[sql.index("ALTER TABLE email_messages ADD CONSTRAINT"):
                      sql.index("NOT VALID;") + len("NOT VALID;")]
            with db.engine.begin() as c:
                c.execute(text(add))
        raw = db.engine.raw_connection()
        try:
            cur = raw.cursor()
            cur.execute(f'SET ROLE "{db.role}"')
            cur.execute(_migration().read_text(encoding="utf-8"))
            cur.execute("RESET ROLE")
            raw.commit()
        finally:
            raw.close()
        assert not _present(db, t, graph)
        assert _constraint(db)[1] is False

    @pytest.mark.parametrize("bound", [False, True])
    async def test_g_the_drafting_upsert_of_an_empty_draft_passes(self, private_db,
                                                                  bound):
        from gateway.routes.email.automation.drafting import _upsert_local_draft
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        t = _tenant(private_db, "gmail")
        role = private_db.role if bound else None
        pmid = _pid("gmail")
        aeng = create_async_engine(
            private_db.engine.url.set(drivername="postgresql+asyncpg"))
        try:
            for _ in range(2):  # the insert, then the update
                async with aeng.connect() as conn, conn.begin():
                    if role:
                        await conn.execute(text(f'SET LOCAL ROLE "{role}"'))
                    await conn.execute(
                        text("SELECT set_config('app.tenant_id', :o, true)"), {"o": t.org})
                    rid = await _upsert_local_draft(
                        conn, t.account, pmid, thread_id=None, owner_email="",
                        to_email="", subject="", body="")
                    assert rid
        finally:
            await aeng.dispose()
        with private_db.engine.connect() as c:
            row = c.execute(text(
                "SELECT received_at, subject, body_text FROM email_messages "
                "WHERE account_id = :a AND provider_message_id = :p"),
                {"a": t.account, "p": pmid}).one()
        assert row.received_at is not None and row.subject == "" and row.body_text == ""
