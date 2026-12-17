"""Task 6029: the row of an IMAP UID never holds two mails (R8).

An IMAP server that builds a folder again gives the UIDs to other mails. One
sync after that wrote the NEW mail's subject and Message-ID in the row of the
OLD mail, and the upsert kept the old HTML, because the new mail had none. A
forward of "Lunch?" then sent the old mail's salary table to an outside person.

Each test stores the mails with the REAL upsert on a real database, and the
last ones forward the mail through the real route.

Run: ``uv run pytest tests/unit/test_email_row_of_another_mail_r8.py -q -rs``
"""
from __future__ import annotations

import dataclasses
import uuid
from typing import Any

import pytest
from acb_common.tenant_redis import TenantRedis
from email_ingestion import persist
from email_ingestion.providers import imap as imap_mod
from email_ingestion.providers.base import EmailMessage as StoredMail
from email_ingestion.providers.imap import IMAPProvider
from gateway.db import tenant_session
from gateway.routes.email import core
from gateway.routes.email.transport import forward as fwd
from gateway.routes.email.transport import imap_files as files_mod
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_forward_imap import _parts, _Smtp, _words
from tests.unit.test_email_imap_files import (  # noqa: F401
    _DB_GATE,
    PDF,
    _add,
    _assert_non_priv,
    _bound,
    _BytesRedis,
    _mail,
    _Mailbox,
    _purge,
    _unbound,
    _user,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE
WHEN = "01-Dec-2026 10:00:00 +0000"


def _old() -> Any:
    """The mail that had the UID. Each word of it holds SALARY."""
    msg = _mail("SALARY")
    msg.set_content("SALARY text")
    msg.add_alternative("<p>SALARY html</p>", subtype="html")
    msg["List-Unsubscribe"] = "<https://SALARY.example/u>"
    return _add(msg, "SALARY.pdf", PDF)


def _new(kind: str) -> Any:
    msg = _mail("Lunch")
    if kind == "html-only":
        msg.set_content("<p>Lunch at one?</p>", subtype="html")
    else:
        msg.set_content("Lunch at one?" if kind == "text-only" else "")
    return msg


def _parsed(mail: Any, **over: Any) -> Any:
    """The mail as the IMAP import parses it, with UID 1."""
    msg = imap_mod._parse_one_imap_message(
        mail.as_bytes().decode("utf-8", "replace"), "1", [], WHEN)
    return dataclasses.replace(msg, **over)


class _Box:
    """One mailbox of one member, on a real database."""

    def __init__(self, ladder: Any, provider: str = "imap") -> None:
        self.p, self.org = ladder, ladder.org_a
        self.member = f"row-{uuid.uuid4().hex[:8]}@em-row.test"
        with self.p.admin_engine.begin() as c:
            self.acc = str(c.execute(text(
                "INSERT INTO email_accounts (user_id, provider, email_address, "
                "credentials_encrypted, organization_id) VALUES (:u, :p, :u, 'x', "
                "CAST(:o AS uuid)) RETURNING id"),
                {"u": self.member, "p": provider, "o": self.org}).scalar_one())

    async def sync(self, *mails: Any) -> None:
        dsn = self.p.app_url.render_as_string(hide_password=False)
        async with tenant_engine_scope(dsn):
            with _bound(self.org):
                for msg in mails:
                    async with tenant_session() as db:
                        await persist.upsert_message(db, self.acc, msg)

    def sql(self, statement: str, **params: Any) -> Any:
        with self.p.admin_engine.begin() as c:
            res = c.execute(text(statement), {"acc": self.acc, **params})
            return res.fetchall() if res.returns_rows else None

    def row(self) -> Any:
        [row] = self.sql("SELECT m.*, m::text AS everything FROM email_messages m "
                         "WHERE account_id = CAST(:acc AS uuid)")
        return row

    def count(self, table: str) -> int:
        return self.sql(f"SELECT count(*) FROM {table} t JOIN email_messages m ON m.id = "
                        "t.message_id WHERE m.account_id = CAST(:acc AS uuid)")[0][0]

    def use(self) -> None:
        """What Metorite and its member leave on a row."""
        self.sql(
            "UPDATE email_messages SET categories = '{SALARY}', is_read = true, "
            "snoozed_until = now() + interval '9 days', insights_at = now(), "
            "insights_tries = 2, invite_tries = 0, rules_processed_at = '2026-12-01' "
            "WHERE account_id = CAST(:acc AS uuid)")
        rid = self.row().id
        self.sql("INSERT INTO email_embeddings (message_id, account_id, embedding, model, "
                 "content_hash, organization_id) VALUES (:r, CAST(:acc AS uuid), "
                 "array_fill(0.1, ARRAY[1536])::vector, 'm', 'h', CAST(:o AS uuid))",
                 r=rid, o=self.org)
        self.sql("INSERT INTO email_insights (organization_id, account_id, message_id, domain, "
                 "fact_type, title, quote, confidence, extractor_version, dedupe_key) VALUES "
                 "(CAST(:o AS uuid), CAST(:acc AS uuid), :r, 'finance', 'x', 'SALARY', "
                 "'SALARY', 1, 'v', :k)", r=rid, o=self.org, k=uuid.uuid4().hex)


    def rule_run(self, status: str) -> None:
        self.sql("INSERT INTO email_executed_rules (account_id, message_id, "
                 "provider_message_id, status, organization_id) VALUES (CAST(:acc AS uuid), "
                 ":r, '1', :s, CAST(:o AS uuid))", r=self.row().id, s=status, o=self.org)

    def rule_runs(self) -> list[Any]:
        return [tuple(r) for r in self.sql(
            "SELECT status, message_id, provider_message_id FROM email_executed_rules "
            "WHERE account_id = CAST(:acc AS uuid) ORDER BY status")]


@pytest.fixture()
def box(promoted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    made: list[_Box] = []

    def _make(provider: str = "imap") -> _Box:
        made.append(_Box(promoted, provider))
        return made[-1]

    yield _make
    _purge(promoted.admin_engine, [b.acc for b in made])


@pytest.mark.parametrize("kind", ["text-only", "html-only", "empty"])
async def test_the_row_keeps_nothing_of_the_old_mail(box, kind) -> None:
    b = box()
    await b.sync(_parsed(_old()))
    b.use()
    before = b.row()
    assert "SALARY" in before.everything and "salari" in before.everything
    assert (b.count("email_attachments"), b.count("email_embeddings"),
            b.count("email_insights")) == (1, 1, 1)

    await b.sync(_parsed(_new(kind)))

    row = b.row()
    assert (row.id, row.subject, row.internet_message_id) == (
        before.id, "Mail Lunch", "<Lunch@test>")
    # Each column, and the search column with the stem of the word.
    assert "salar" not in row.everything.lower(), row.everything
    assert ("Lunch at one?" in (row.body_text or "")) == (kind == "text-only")
    assert bool(row.body_html) == (kind == "html-only")
    assert [b.count(t) for t in ("email_attachments", "email_embeddings", "email_insights")
            ] == [0, 0, 0]
    assert (row.categories, row.snoozed_until, row.is_read) == ([], None, False)
    assert (row.insights_at, row.insights_tries, row.invite_tries) == (None, 0, None)
    # The rules do not run again: a rule can send mail out.
    assert row.rules_processed_at == before.rules_processed_at is not None


async def test_an_old_mail_with_only_an_id_and_a_date_takes_its_new_mail(box) -> None:
    """Task 5258 (DIG-7a, review P1 of 2026-12-17). An old mail with no
    sender, no subject, no recipient and no file (spam) passes the CHECK of
    migration 787 only by its Message-ID and its date. The empty step must
    not fail the CHECK, else the sync of the mailbox stops on each cycle.
    Mutation: ``internet_message_id = NULL`` in ``_EMPTY_OTHER_MAIL`` ->
    red (SQLSTATE 23514)."""
    b = box()
    spam = dataclasses.replace(
        _parsed(_old()), from_address=None, subject="(no subject)",
        to_addresses=[], cc_addresses=[], bcc_addresses=[], attachments=[],
        has_attachments=False, internet_message_id="<Spam@test>",
        thread_id="<Spam@test>", unsubscribe_link=None)
    await b.sync(spam)
    assert b.row().internet_message_id == "<Spam@test>"
    await b.sync(_parsed(_new("text-only")))
    row = b.row()
    assert (row.subject, row.internet_message_id, row.thread_id) == (
        "Mail Lunch", "<Lunch@test>", "<Lunch@test>")
    assert "salar" not in row.everything.lower(), row.everything


async def test_an_old_rule_run_never_acts_on_the_new_mail(box) -> None:
    """The approve and the undo of a run act on the provider id that it holds.
    A run that waits for an answer is closed, and no run names the new mail."""
    b = box()
    await b.sync(_parsed(_old()))
    for status in ("PENDING", "APPLIED", "FAILED"):
        b.rule_run(status)
    await b.sync(_parsed(_old()))  # the same mail: nothing changes
    assert [s for s, _m, _p in b.rule_runs()] == ["APPLIED", "FAILED", "PENDING"]
    assert all(p == "1" and m for _s, m, p in b.rule_runs())
    await b.sync(_parsed(_new("text-only")))
    assert b.rule_runs() == [(s, None, None) for s in ("APPLIED", "FAILED", "SKIPPED")]


async def test_the_files_of_the_new_mail_come_in(box) -> None:
    b = box()
    await b.sync(_parsed(_old()), _parsed(_add(_new("text-only"), "menu.pdf", PDF)))
    assert [r.filename for r in b.sql(
        "SELECT filename FROM email_attachments a JOIN email_messages m ON m.id = a.message_id "
        "WHERE m.account_id = CAST(:acc AS uuid)")] == ["menu.pdf"]
    assert b.row().attachment_names == "menu.pdf"


@pytest.mark.parametrize(("stored", "incoming"), [
    ("<SALARY@test>", "<SALARY@test>"), (None, "<Lunch@test>"), ("<SALARY@test>", None),
    ("<cut", "<Lunch@test>"), ("<SALARY@test>", "<cut"),
], ids=["same", "none-stored", "none-incoming", "odd-stored", "odd-incoming"])
async def test_a_re_sync_with_no_proof_of_another_mail_keeps_the_row(
    box, stored, incoming,
) -> None:
    b = box()
    await b.sync(_parsed(_old(), internet_message_id=stored))
    b.use()
    await b.sync(_parsed(_new("empty"), internet_message_id=incoming))
    row = b.row()
    assert "SALARY html" in row.body_html and list(row.categories) == ["SALARY"]
    assert b.count("email_embeddings") == b.count("email_insights") == 1


@pytest.mark.parametrize("provider", ["gmail", "microsoft"])
async def test_gmail_and_outlook_do_not_change(box, provider) -> None:
    """They never use an id twice, so a new Message-ID there is the same mail."""
    assert StoredMail.__dataclass_fields__["provider_id_reusable"].default is False
    b = box(provider)
    await b.sync(_parsed(_old(), provider_id_reusable=False))
    b.use()
    await b.sync(_parsed(_new("empty"), provider_id_reusable=False))
    row = b.row()
    assert (row.subject, row.internet_message_id) == ("Mail Lunch", "<Lunch@test>")
    assert "SALARY html" in row.body_html and list(row.categories) == ["SALARY"]
    assert [b.count(t) for t in ("email_attachments", "email_embeddings", "email_insights")
            ] == [1, 1, 1]


@pytest.mark.parametrize("how", ["synced", "mixed-by-a-past-sync"])
@pytest.mark.parametrize("kind", ["text-only", "html-only"])
async def test_a_forward_after_the_rebuild_sends_the_new_mail_only(
    monkeypatch, box, kind, how,
) -> None:
    b = box()
    server = _Mailbox(monkeypatch, _new(kind))  # UID 1 names the new mail
    monkeypatch.undo()
    [msg] = (await server.provider().sync_messages(None)).messages
    await b.sync(_parsed(_old()), msg)
    if how != "synced":
        b.sql("UPDATE email_messages SET snippet = 'SALARY', body_html = COALESCE(body_html, "
              "'<p>SALARY</p>'), body_text = COALESCE(NULLIF(body_text, ''), 'SALARY') "
              "WHERE account_id = CAST(:acc AS uuid)")
        assert "SALARY" in b.row().everything

    def _provider(*_a: Any) -> IMAPProvider:
        p = server.provider()
        p.credentials = {"smtp_host": "smtp.x.test", "smtp_port": 465,
                         "smtp_username": b.member, "smtp_password": "x"}
        return p

    _Smtp.got, _Smtp.at = [], ""
    monkeypatch.setattr(files_mod, "get_tenant_redis",
                        lambda *, binary=False: TenantRedis(_BytesRedis()))
    monkeypatch.setattr(core, "_decrypt_credentials", lambda _blob: ({}, None))
    monkeypatch.setattr(core, "_instantiate_provider", _provider)
    monkeypatch.setattr(imap_mod, "pinned_public_address", lambda *_a: "203.0.113.9")
    monkeypatch.setattr(imap_mod, "_PinnedSMTP_SSL", _Smtp)
    async with tenant_engine_scope(b.p.app_url.render_as_string(hide_password=False)):
        with _bound(b.org):
            await fwd.forward_email(
                fwd.ForwardEmailRequest(message_id=str(b.row().id), to=["x@out.test"]),
                user=_user(b.member, b.org))
    [(_to, sent)] = _Smtp.got
    assert sent["Subject"] == "Fwd: Mail Lunch"
    assert "Lunch at one?" in _words(sent) and "SALARY" not in _words(sent)
    assert _parts(sent) == []
