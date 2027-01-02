"""A stored draft records what it is: new mail, a reply or a forward (SG-5b, R8).

Spec: ``email_app_master_plan.md`` §23.3.6 decisions 1, 4 to 6 and 9 (task 2513).
``email_messages.draft_kind`` holds ``new``, ``reply`` or ``forward``, and NULL
means "not recorded". Part 2: each server writer signs with its kind, and
``/drafts/send`` and the PUT read the kind of the row.

The real routes and the real SQL run against the promoted two-org catalog of
``test_h3_rls_promotion_rehearsal``, under FORCE RLS, as ``acb_app_h3rls``
(NOSUPERUSER, NOBYPASSRLS). The provider is a fake, so no mail leaves. With no
``TENANT_LADDER_DATABASE_URL`` the database half skips, and a skip is no pass.

``test_email_draft_kind_calls.py`` holds the scan of the callers. A database
file that also lists Python files runs for every Python change (CIV-3d).

Mutations this file catches (R7):

* the synced INSERT or ``_SYNCED_COLUMNS`` names the column ->
  ``test_the_sync_never_names_the_column``;
* the upsert writes ``EXCLUDED.draft_kind`` with no COALESCE ->
  ``test_a_save_with_no_kind_keeps_the_kind``;
* the PUT rule gives ``new`` to an update by ``draft_id`` ->
  ``test_an_edit_and_a_narrowed_save_keep_reply``;
* ``_EMPTY_OTHER_MAIL`` leaves the kind of the old draft ->
  ``test_a_new_mail_in_the_row_clears_the_kind``;
* a writer signs with ``new``, or ``/drafts/send`` leaves ``draft_kind`` out of
  its SELECT -> ``test_a_server_draft_carries_the_form_of_its_kind``;
* the PUT signs before it reads the kind ->
  ``test_an_edit_signs_with_the_stored_kind_and_a_named_kind_wins``;
* a seal or a strip misses the compact form ->
  ``test_a_second_chat_draft_updates_the_first`` and
  ``test_a_narrowed_held_send_goes``;
* the settings answer leaves out a form of another mode ->
  ``test_a_compact_draft_keeps_one_form_after_the_mode_changed``;
* the rule stores the sender and not the Reply-To in ``none`` mode ->
  ``test_a_card_send_of_a_rule_draft_with_a_reply_to_goes``;
* a seal takes the rule of a send for a name in a sentence (task 6608) ->
  ``test_a_card_and_a_schedule_of_main_send_a_name_in_a_sentence``.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_draft_kind_r8.py -v -rs
"""

# ruff: noqa: F811 -- `promoted` and `app_engine` are fixtures of an import.
from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from email_ingestion import persist
from fastapi import BackgroundTasks
from gateway.routes.email import core, signature_render, signature_settings
from gateway.routes.email.automation import (
    actions,
    assistant,
    drafting,
    held_card,
    reply_card,
)
from gateway.routes.email.signature import signature_html, signature_text
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit import _attachment_provider
from tests.unit._attachment_provider import put_saver, put_sender
from tests.unit._tenant_ladder import exec_ladder_files
from tests.unit.test_email_drafts_keep_html import _box, _drop, _save, _seed_mail
from tests.unit.test_email_reply_draft_upsert_r8 import _Box, _chat_draft, _wire
from tests.unit.test_email_scheduler_tenancy import _assert_non_priv
from tests.unit.test_email_upsert_guard import _Msg
from tests.unit.test_gmail_send_and_drafts import RAVI, _as_member
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ROOT = Path(__file__).resolve().parents[2]
KINDS = ("new", "reply", "forward")
NOBODY: dict[str, list[str]] = {"to": [], "cc": [], "bcc": []}


# ── the sync, with no database ──────────────────────────────────────────────


def test_the_sync_never_names_the_column() -> None:
    """The provider does not know the kind, so a sync that named the column
    would clear it on each pass."""
    assert "provider_message_id" in persist._INSERT
    assert "draft_kind" not in persist._INSERT
    assert "draft_kind" not in repr(persist._SYNCED_COLUMNS)
    assert "draft_kind" not in persist._ON_CONFLICT_UPDATE


# ── the rule of the PUT, and the refusals ───────────────────────────────────


@pytest.mark.parametrize(("fields", "kind"), [
    ({}, "new"),
    ({"reply_to_message_id": "m"}, "reply"),
    ({"draft_id": "d"}, None),
    ({"draft_id": "d", "reply_to_message_id": "m"}, "reply"),
    ({"kind": "forward"}, "forward"),
    ({"kind": "forward", "reply_to_message_id": "m"}, "forward"),
    ({"kind": "new", "draft_id": "d"}, "new"),
])
def test_the_put_rule(fields: dict[str, str], kind: str | None) -> None:
    req = drafting.DraftUpsertRequest(account_id="a", **fields)
    assert drafting._put_draft_kind(req) == kind


def test_the_put_refuses_another_kind() -> None:
    with pytest.raises(ValidationError):
        drafting.DraftUpsertRequest(account_id="a", kind="reply_all")


async def test_the_upsert_refuses_another_kind_before_any_sql() -> None:
    db = AsyncMock()
    for bad in ("reply_all", "", "NEW"):
        with pytest.raises(ValueError, match="unknown draft kind"):
            await drafting._upsert_local_draft(
                db, "a", "p", kind=bad, thread_id=None, owner_email="", to_email="",
                subject="", body="")
    db.execute.assert_not_awaited()


# ── the migration ───────────────────────────────────────────────────────────


def _migration() -> Path:
    """The file, found by CONTENT and never by number (R1)."""
    [found] = [p for p in (ROOT / "infra/postgres").glob("[0-9]*_*.sql")
               if "ADD COLUMN IF NOT EXISTS draft_kind" in p.read_text(encoding="utf-8")]
    return found


def test_the_migration_is_expand_only() -> None:
    body = "\n".join(ln for ln in _migration().read_text(encoding="utf-8").splitlines()
                     if not ln.lstrip().startswith("--"))
    assert body.lstrip().startswith("SET lock_timeout = '5s';")
    assert "ADD COLUMN IF NOT EXISTS draft_kind TEXT;" in body
    assert not re.search(r"\b(DEFAULT|UPDATE|NOT NULL)\b", body)
    # The scan of VALIDATE never runs under the lock of ADD CONSTRAINT.
    assert not re.search(r"^\s*(BEGIN|COMMIT)\s*;", body, re.M)
    assert body.index("NOT VALID") < body.index("END $$;") < body.index("VALIDATE CONSTRAINT")


@_DB_GATE
def test_the_migration_runs_two_times(promoted) -> None:
    """From a table with no column, inside one transaction that rolls back."""
    with promoted.admin_engine.connect() as c:
        c.execute(text("ALTER TABLE email_messages DROP COLUMN draft_kind"))
        for _ in range(2):
            exec_ladder_files(c, [str(_migration())])
            assert tuple(c.execute(text(
                "SELECT data_type, is_nullable, column_default FROM information_schema.columns"
                " WHERE table_schema = 'public' AND table_name = 'email_messages'"
                " AND column_name = 'draft_kind'")).one()) == ("text", "YES", None)
            assert c.execute(text(
                "SELECT convalidated FROM pg_constraint WHERE conrelid ="
                " 'email_messages'::regclass AND conname ="
                " 'email_messages_draft_kind_check'")).scalars().all() == [True]
        c.rollback()


# ── the database half ───────────────────────────────────────────────────────


@pytest.fixture()
def m(promoted, app_engine, monkeypatch) -> Iterator[SimpleNamespace]:
    """One mailbox of one member, with a received mail to answer. The provider
    keeps the id of a draft, as Outlook does."""
    _assert_non_priv(app_engine)
    box = _Box()
    m = _box(promoted, monkeypatch, "outlook", lambda: box.provider())
    m.box = box
    m.mail = _seed_mail(m.admin, org=m.org, account_id=m.aid, pmid="i-1")
    put_saver(monkeypatch)
    try:
        yield m
    finally:
        _drop(m)


def _drafts(m: SimpleNamespace) -> list[Any]:
    with m.admin.connect() as c:
        return list(c.execute(text(
            "SELECT id::text AS id, provider_message_id, subject, body_text, draft_kind"
            " FROM email_messages WHERE account_id = CAST(:a AS uuid)"
            " AND provider_message_id <> 'i-1'"), {"a": m.aid}).fetchall())


def _kind(m: SimpleNamespace) -> str | None:
    """The kind of the ONE draft of the mailbox."""
    [row] = _drafts(m)
    return row.draft_kind


async def _write(m: SimpleNamespace, kind: str | None, pmid: str = "d-1",
                 body: str = "Hi.") -> str:
    """One call of the ONE writer of a local draft, as the member."""
    async with _as_member(m), drafting._tenant_session() as db:
        return await drafting._upsert_local_draft(
            db, m.aid, pmid, kind=kind, thread_id="t-r", owner_email=m.owner,
            to_email=RAVI, subject="Quote", body=body)


async def _sync(m: SimpleNamespace, pmid: str = "d-1", *, imap: bool = False,
                **over: Any) -> bool:
    msg = _Msg(**{"provider_message_id": pmid, "folder": "drafts", "attachments": [],
                  "has_attachments": False, "internet_message_id": None, **over})
    msg.provider_id_reusable = imap  # type: ignore[attr-defined]
    async with _as_member(m), drafting._tenant_session() as db:
        return await persist.upsert_message(db, m.aid, msg)


@_DB_GATE
@pytest.mark.parametrize("bad", ["reply_all", "", "NEW"])
async def test_the_check_refuses_another_value(m, bad) -> None:
    await _write(m, "new")
    with pytest.raises(IntegrityError, match="email_messages_draft_kind_check"):
        async with _as_member(m), drafting._tenant_session() as db:
            await db.execute(text(
                "UPDATE email_messages SET draft_kind = :k WHERE account_id = :a"),
                {"k": bad, "a": m.aid})


@_DB_GATE
@pytest.mark.parametrize("kind", [*KINDS, None])
async def test_the_upsert_writes_the_kind(m, kind) -> None:
    await _write(m, kind)
    assert _kind(m) == kind


@_DB_GATE
@pytest.mark.parametrize("kind", KINDS)
async def test_a_save_with_no_kind_keeps_the_kind(m, kind) -> None:
    await _write(m, kind)
    await _write(m, None, body="Second.")
    [row] = _drafts(m)
    assert (row.draft_kind, row.body_text) == (kind, "Second.")


@_DB_GATE
async def test_a_later_kind_wins(m) -> None:
    await _write(m, "new")
    await _write(m, "forward")
    assert _kind(m) == "forward"


@_DB_GATE
async def test_a_move_keeps_the_kind(m) -> None:
    """The sync copied the new id first, with no kind. That copy goes, and the
    local row keeps its kind."""
    local = await _write(m, "reply")
    await _sync(m, "d-2")
    async with _as_member(m), drafting._tenant_session() as db:
        await drafting._move_local_draft(db, m.aid, local, "d-2")
    [row] = _drafts(m)
    assert (row.id, row.provider_message_id, row.draft_kind) == (local, "d-2", "reply")


@_DB_GATE
async def test_a_sync_upsert_keeps_the_kind(m) -> None:
    await _write(m, "reply")
    assert await _sync(m, subject="From the provider") is True
    [row] = _drafts(m)
    assert (row.subject, row.draft_kind) == ("From the provider", "reply")


@_DB_GATE
async def test_the_upsert_sets_the_kind_of_a_row_that_the_sync_wrote(m) -> None:
    await _sync(m)
    assert _kind(m) is None
    await _write(m, "reply")
    assert _kind(m) == "reply"


@_DB_GATE
async def test_a_new_mail_in_the_row_clears_the_kind(m) -> None:
    """Task 6029: an IMAP server gave the UID of the draft to another mail."""
    await _write(m, "reply")
    await _sync(m, internet_message_id="<old@contoso.test>")
    assert _kind(m) == "reply"
    await _sync(m, internet_message_id="<new@contoso.test>", folder="inbox",
                subject="Another mail", imap=True)
    [row] = _drafts(m)
    assert (row.subject, row.draft_kind) == ("Another mail", None)


# ── each writer ─────────────────────────────────────────────────────────────


async def _draft_reply(m: SimpleNamespace, mp: pytest.MonkeyPatch) -> None:
    _wire(mp, m, ["Drafted."])
    assert (await _chat_draft(m, m.mail))["created"]


async def _drafts_save(m: SimpleNamespace, mp: pytest.MonkeyPatch) -> None:
    mp.setattr(drafting, "_reply_to_list", AsyncMock(return_value=[RAVI]))
    async with _as_member(m):
        out = await drafting.save_draft(drafting.SaveDraftRequest(
            account_id=m.aid, message_id=m.mail, body="Edited."), user=m.me)
    assert out["created"]


async def _reply_card(m: SimpleNamespace, _mp: pytest.MonkeyPatch) -> None:
    mail = SimpleNamespace(account_id=m.aid, thread_id="t-r", provider_message_id="i-1",
                           address=m.owner)
    async with _as_member(m):
        local, _kept = await reply_card._write_draft(
            mail, m.owner, [RAVI], [], "Re: Quote", "From the card.")
    assert local


def _rule(**action: Any) -> Any:
    async def run(m: SimpleNamespace, _mp: pytest.MonkeyPatch) -> None:
        errors: list[dict[str, str]] = []
        async with _as_member(m), drafting._tenant_session() as db:
            # As ``runner`` does: the forms of the mailbox go to the actions.
            about, forms = await assistant._load_assistant_about(db, m.aid)
            done = await actions._apply_rule_actions(
                db, m.box.provider(), m.mail, "i-1", [action],
                {"from": RAVI, "subject": "Quote", "body": "Can you check?",
                 "thread_id": "t-r", "self": m.owner}, about, forms,
                user_email=m.owner, account_id=m.aid, errors_out=errors)
        assert (done, errors) == ([action["type"]], [])
    return run


def _put(**fields: Any) -> Any:
    async def run(m: SimpleNamespace, _mp: pytest.MonkeyPatch) -> None:
        body = {**fields}
        if body.get("reply_to_message_id"):
            body["reply_to_message_id"] = m.mail
        await _save(m, to=[RAVI], subject="Quote", body="Typed.", **body)
    return run


async def _held_new(m: SimpleNamespace, _mp: pytest.MonkeyPatch) -> None:
    rec = {"account_id": m.aid, "subject": "Quote", "body": "New mail.", "rows": []}
    async with _as_member(m):
        out = await held_card._save_new(rec, {**NOBODY, "to": [RAVI]}, [], m.me)
    assert out["draft_id"]


async def _new_mail_card(m: SimpleNamespace, _mp: pytest.MonkeyPatch) -> None:
    """The seam that ``new_mail_card.act_new_mail`` saves through."""
    async with _as_member(m):
        await drafting.save_chat_draft(
            {"account_id": m.aid, "to": [RAVI], "subject": "Quote", "body": "New mail.",
             "from_chat": True, "body_markdown": True},
            m.me, thread="", member=m.owner, org=m.org)


@_DB_GATE
@pytest.mark.parametrize(("write", "kind"), [
    pytest.param(_draft_reply, "reply", id="draft-reply"),
    pytest.param(_drafts_save, "reply", id="drafts-save"),
    pytest.param(_reply_card, "reply", id="reply-card"),
    pytest.param(_rule(type="DRAFT_EMAIL", content="Thanks."), "reply", id="rule-draft"),
    pytest.param(_rule(type="REPLY", content="Thanks."), "reply", id="rule-reply"),
    pytest.param(_rule(type="FORWARD", to_address="ops@contoso.test"), "forward",
                 id="rule-forward"),
    pytest.param(_put(), "new", id="put-new"),
    pytest.param(_put(reply_to_message_id=True), "reply", id="put-reply"),
    pytest.param(_put(kind="forward"), "forward", id="put-forward"),
    pytest.param(_held_new, "new", id="held-card-new"),
    pytest.param(_new_mail_card, "new", id="new-mail-card"),
])
async def test_each_writer_stores_its_kind(m, monkeypatch, write, kind) -> None:
    await write(m, monkeypatch)
    assert _kind(m) == kind


@_DB_GATE
async def test_an_edit_and_a_narrowed_save_keep_reply(m, monkeypatch) -> None:
    """The chat's ``edit_draft`` and the held card's ``_narrow_draft`` each
    save by ``draft_id`` and name no kind."""
    await _put(reply_to_message_id=True)(m, monkeypatch)
    [row] = _drafts(m)
    await _save(m, draft_id=row.id, to=[RAVI, "ana@contoso.test"], subject="Re: Quote",
                body="Edited in the chat.", from_chat=True, body_markdown=True)
    [edited] = _drafts(m)
    assert (edited.id, edited.body_text, edited.draft_kind) == (
        row.id, "Edited in the chat.", "reply")
    async with _as_member(m):
        await held_card._narrow_draft(
            m.me, {"draft_id": row.id, "account_id": m.aid,
                   "held": {**NOBODY, "to": [RAVI, "ana@contoso.test"]}},
            {**NOBODY, "to": [RAVI]}, live_text="Edited in the chat.")
    with m.admin.connect() as c:
        to = c.execute(text("SELECT to_addresses FROM email_messages WHERE id ="
                            " CAST(:i AS uuid)"), {"i": row.id}).scalar_one()
    assert [a["email"] for a in to] == [RAVI]
    assert _kind(m) == "reply"


@_DB_GATE
async def test_the_imap_fallback_keeps_the_kind(m, monkeypatch) -> None:
    """IMAP cannot update a draft, so a save makes a fresh one and moves the
    local row to its id."""
    await _put(reply_to_message_id=True)(m, monkeypatch)
    [row] = _drafts(m)
    make = m.box.provider

    def imap() -> Any:
        box = make()
        box.update_draft = AsyncMock(side_effect=NotImplementedError)
        return box

    monkeypatch.setattr(m.box, "provider", imap)
    await _save(m, draft_id=row.id, to=[RAVI], subject="Re: Quote", body="Again.")
    [moved] = _drafts(m)
    assert (moved.id, moved.body_text, moved.draft_kind) == (row.id, "Again.", "reply")
    assert moved.provider_message_id != row.provider_message_id


# ── part 2: each writer and the send use the kind ───────────────────────────

_FIELDS = {"name": "Asha Rao", "title": "Sales Lead", "company": "Contoso",
           "phone": "+91 98450 12345"}
_FULL = signature_render.render("classic", _FIELDS)[1]
_SHORT = signature_render.render(signature_render.SHORT_LAYOUT, _FIELDS)[1]
#: ``reply_mode`` -> the signature of a reply and of a forward.
_FORM = {"full": _FULL, "short": _SHORT, "none": ""}
MODES = pytest.mark.parametrize("mode", list(_FORM))


def _signed(body: str, form: str, quote: str = "") -> str:
    return "\n\n".join(p for p in (body, form, quote) if p)


def _template(m: SimpleNamespace, mp: pytest.MonkeyPatch, mode: str) -> None:
    """The flag holds the org, and the mailbox has a ``template`` row."""
    mp.setattr(get_settings(), "email_signature_templates_orgs", m.org, raising=False)
    with m.admin.begin() as c:
        c.execute(text(
            "INSERT INTO email_signature_settings (account_id, organization_id, mode,"
            " layout, fields, reply_mode) VALUES (CAST(:a AS uuid), CAST(:o AS uuid),"
            " 'template', 'classic', CAST(:f AS jsonb), :r)"),
            {"a": m.aid, "o": m.org, "f": json.dumps(_FIELDS), "r": mode})


def _sender(m: SimpleNamespace, mp: pytest.MonkeyPatch) -> list[str]:
    """The provider of the box sends. The answer holds the text of each mail
    that left."""
    make, left = m.box.provider, []

    def provider() -> Any:
        box = make()

        async def send(pmid: str) -> None:
            left.append(m.box.live[pmid])

        async def people(_pmid: str) -> dict[str, list[str]]:
            return {"to": [RAVI], "cc": [], "bcc": []}

        write = box.update_draft.side_effect

        async def update(pmid: str, **kw: Any) -> str:
            # A PATCH with no body keeps the body (the narrowing).
            return pmid if kw.get("body_text") is None else await write(pmid, **kw)

        box.update_draft = AsyncMock(side_effect=update)
        box.send_draft = AsyncMock(side_effect=send)
        box.get_draft_recipients = AsyncMock(side_effect=people)
        return box

    mp.setattr(m.box, "provider", provider)
    return left


async def _send(m: SimpleNamespace, local: str, **expect: Any) -> None:
    async with _as_member(m):
        out = await drafting.send_draft_endpoint(drafting.DraftSendRequest(
            account_id=m.aid, draft_id=local,
            expect=drafting.DraftExpect(**expect) if expect else None),
            BackgroundTasks(), user=m.me)
    assert out == {"sent": True}


async def _draft_reply_signed(m: SimpleNamespace, mp: pytest.MonkeyPatch,
                              body: str = "Drafted.") -> dict[str, Any]:
    """``/draft-reply`` with the REAL ``_load_assistant_about``."""
    _wire(mp, m, [body])
    mp.setattr(drafting, "_load_assistant_about", assistant._load_assistant_about)
    out = await _chat_draft(m, m.mail)
    assert out["created"] and out["draft"] == _drafts(m)[-1].body_text
    return out


_FWD = ("---------- Forwarded message ----------\nFrom: " + RAVI +
        "\nSubject: Quote\n\nCan you check?")
#: The quoted chain that the composer puts back under the text.
_CHAIN = "On Mon, 9 Nov 2026 10:00:00 +0000, Ravi wrote:\n> Can you check?"


@_DB_GATE
@MODES
@pytest.mark.parametrize(("write", "body", "quote", "at_write"), [
    pytest.param(_draft_reply_signed, "Drafted.", "", True, id="draft-reply"),
    pytest.param(_drafts_save, "Edited.", "", True, id="drafts-save"),
    # Answer d: the agreed text of a card does not change. The send adds the form.
    pytest.param(_reply_card, "From the card.", "", False, id="reply-card"),
    pytest.param(_rule(type="DRAFT_EMAIL", content="Thanks."), "Thanks.", "", True,
                 id="rule-draft"),
    pytest.param(_rule(type="REPLY", content="Thanks."), "Thanks.", "", True, id="rule-reply"),
    pytest.param(_rule(type="FORWARD", content="For you.", to_address=RAVI), "For you.", _FWD,
                 True, id="rule-forward"),
    pytest.param(_put(reply_to_message_id=True), "Typed.", "", True, id="put-reply"),
])
async def test_a_server_draft_carries_the_form_of_its_kind(
        m, monkeypatch, write, body, quote, at_write, mode) -> None:
    """Done-when a and b. The row and the provider hold the form of the mode
    once, above the quote. The mail that ``/drafts/send`` sends holds it once,
    and none in ``none`` mode."""
    _template(m, monkeypatch, mode)
    left = _sender(m, monkeypatch)
    await write(m, monkeypatch)
    [row] = _drafts(m)
    want = _signed(body, _FORM[mode], quote)
    assert row.body_text == (want if at_write else body)
    assert m.box.live[row.provider_message_id] == row.body_text
    await _send(m, row.id)
    assert left == [want]
    assert _drafts(m) == []


@_DB_GATE
@pytest.mark.parametrize(("kind", "want"), [
    ("reply", ""), ("forward", ""), ("new", _FULL), (None, _FULL)])
async def test_the_send_reads_the_kind_of_the_row(m, monkeypatch, kind, want) -> None:
    """NULL reads as ``new``, the known limit of decision 7."""
    _template(m, monkeypatch, "none")
    left = _sender(m, monkeypatch)
    m.box.live["d-1"] = "Hi."
    await _send(m, await _write(m, kind))
    assert left == [_signed("Hi.", want)]


@_DB_GATE
async def test_an_old_reply_with_the_full_form_gets_no_second_one(m, monkeypatch) -> None:
    _template(m, monkeypatch, "short")
    left = _sender(m, monkeypatch)
    body = m.box.live["d-1"] = _signed("Hi.", _FULL)
    await _send(m, await _write(m, "reply", body=body))
    assert left == [body]


@_DB_GATE
@MODES
async def test_an_edit_signs_with_the_stored_kind_and_a_named_kind_wins(
        m, monkeypatch, mode) -> None:
    """Answer a. ``edit_draft`` saves a new text by ``draft_id`` and names no
    kind, so the save reads the kind of the row. A kind of the request wins."""
    _template(m, monkeypatch, mode)
    await _put(reply_to_message_id=True)(m, monkeypatch)
    [row] = _drafts(m)
    await _save(m, draft_id=row.id, to=[RAVI], subject="Re: Quote", body="Edited.",
                from_chat=True)
    [edited] = _drafts(m)
    assert (edited.body_text, edited.draft_kind) == (_signed("Edited.", _FORM[mode]), "reply")
    await _save(m, draft_id=row.id, to=[RAVI], subject="Quote", body="Again.", kind="new")
    [named] = _drafts(m)
    assert (named.body_text, named.draft_kind) == (_signed("Again.", _FULL), "new")


@_DB_GATE
@MODES
async def test_a_pop_out_save_and_send_gives_one_form(m, monkeypatch, mode) -> None:
    """The full composer opens the draft with its own text. Its save names the
    draft and no kind, and it carries the quote. The row keeps ``reply``, and
    the mail holds the form of the mode once."""
    _template(m, monkeypatch, mode)
    left = _sender(m, monkeypatch)
    await _draft_reply_signed(m, monkeypatch)
    [row] = _drafts(m)
    body = f"Dear Ravi. {row.body_text}\n\n{_CHAIN}"
    await _save(m, draft_id=row.id, to=[RAVI], subject="Re: Quote", body=body)
    [saved] = _drafts(m)
    assert (saved.id, saved.body_text, saved.draft_kind) == (row.id, body, "reply")
    await _send(m, row.id)
    assert left == [_signed("Dear Ravi. Drafted.", _FORM[mode], _CHAIN)]


@_DB_GATE
@MODES
async def test_a_second_chat_draft_updates_the_first(m, monkeypatch, mode) -> None:
    """The chat knows its own draft again, in each form, so it never reads as
    edited by the member. Discard then trashes it."""
    _template(m, monkeypatch, mode)
    await _draft_reply_signed(m, monkeypatch, "First.")
    [first] = _drafts(m)
    out = await _draft_reply_signed(m, monkeypatch, "Second.")
    [row] = _drafts(m)
    assert (row.id, row.body_text, out["kept_draft"]) == (
        first.id, _signed("Second.", _FORM[mode]), False)
    async with _as_member(m):
        assert await drafting.trash_chat_draft(m.owner, m.aid, "t-r", row.id)
    assert _drafts(m) == []


@_DB_GATE
@MODES
async def test_a_chat_card_send_goes(m, monkeypatch, mode) -> None:
    """Decision 9: the card, the held card and the send give one digest, so a
    compact and an unsigned reply go and never answer 409."""
    from gateway.routes.email import account_ref

    _template(m, monkeypatch, mode)
    left = _sender(m, monkeypatch)
    monkeypatch.setattr(core, "provider_session", _attachment_provider.draft_session)
    monkeypatch.setattr(account_ref, "resolve_account_filter",
                        AsyncMock(side_effect=lambda _db, a, *_a, **_k: a))
    await _drafts_save(m, monkeypatch)
    [row] = _drafts(m)
    async with _as_member(m):
        card = await drafting.draft_seal(account_id=m.aid, draft_id=row.id, user=m.me)
        assert await held_card.seal_of(m.owner, m.aid, row.id) == card["text_digest"]
    await _send(m, row.id, to=[RAVI], text_digest=card["text_digest"])
    assert left == [_signed("Edited.", _FORM[mode])]


@_DB_GATE
@MODES
async def test_a_narrowed_held_send_goes(m, monkeypatch, mode) -> None:
    """The member unticks a person on the held card. The save of the narrowing
    names no kind, and it adds no form that the reply does not carry."""
    _template(m, monkeypatch, mode)
    left = _sender(m, monkeypatch)
    monkeypatch.setattr(core, "provider_session", _attachment_provider.draft_session)
    monkeypatch.setattr("gateway.routes.email.transport.messages.get_full_body",
                        AsyncMock(return_value={"body_text": "Edited."}))
    await _drafts_save(m, monkeypatch)
    [row] = _drafts(m)
    people = {**NOBODY, "to": [RAVI, "ana@contoso.test"]}
    with m.admin.begin() as c:
        c.execute(text("UPDATE email_messages SET to_addresses = CAST(:t AS jsonb)"
                       " WHERE id = CAST(:i AS uuid)"),
                  {"i": row.id, "t": json.dumps([{"email": a} for a in people["to"]])})
    async with _as_member(m):
        rec = {"kind": "draft", "account_id": m.aid, "draft_id": row.id, "held": people,
               "seal": await held_card.seal_of(m.owner, m.aid, row.id)}
        out = await held_card._act_draft(rec, {**NOBODY, "to": [RAVI]}, BackgroundTasks(), m.me)
    assert out["action"] == "send"
    assert left == [_signed("Edited.", _FORM[mode])]


@_DB_GATE
@pytest.mark.parametrize("reply_mode", ["none", "short"])
async def test_a_custom_row_in_none_drops_the_signature_and_in_short_keeps_it(
        m, monkeypatch, reply_mode) -> None:
    """Answer b, on the real rows."""
    monkeypatch.setattr(get_settings(), "email_signature_templates_orgs", m.org, raising=False)
    with m.admin.begin() as c:
        c.execute(text("INSERT INTO email_assistant_settings (account_id, organization_id,"
                       " signature) VALUES (CAST(:a AS uuid), CAST(:o AS uuid), 'Asha | Contoso')"
                       ), {"a": m.aid, "o": m.org})
        c.execute(text("INSERT INTO email_signature_settings (account_id, organization_id, mode,"
                       " reply_mode) VALUES (CAST(:a AS uuid), CAST(:o AS uuid), 'custom', :r)"),
                  {"a": m.aid, "o": m.org, "r": reply_mode})
    left = _sender(m, monkeypatch)
    await _drafts_save(m, monkeypatch)
    [row] = _drafts(m)
    want = _signed("Edited.", "" if reply_mode == "none" else "Asha | Contoso")
    assert row.body_text == want
    await _send(m, row.id)
    assert left == [want]


@_DB_GATE
@pytest.mark.parametrize("mode", ["full", "none"])
async def test_a_compact_draft_keeps_one_form_after_the_mode_changed(
        m, monkeypatch, mode) -> None:
    """The draft is of ``short`` mode, and the member then chose another. The
    settings answer still names the compact form, so the composer opens with
    the text as it is (``openingBody``, ``signature.test.ts``). The save and
    the send then keep the one form."""
    _template(m, monkeypatch, "short")
    left = _sender(m, monkeypatch)
    await _draft_reply_signed(m, monkeypatch)
    [row] = _drafts(m)
    with m.admin.begin() as c:
        c.execute(text("UPDATE email_signature_settings SET reply_mode = :r"
                       " WHERE account_id = CAST(:a AS uuid)"), {"r": mode, "a": m.aid})
    async with _as_member(m):
        got = await assistant.get_assistant_settings(account_id=m.aid, user=m.me)
    assert got["signature_texts_held"] == [_FULL, _SHORT]
    assert got["signature_text_reply"] == _FORM[mode]
    # ``openingBody``: a text that holds a known form gets no other.
    assert any(f in row.body_text for f in got["signature_texts_held"])
    body = f"{row.body_text}\n\n{_CHAIN}"
    await _save(m, draft_id=row.id, to=[RAVI], subject="Re: Quote", body=body)
    await _send(m, row.id)
    assert left == [_signed("Drafted.", _SHORT, _CHAIN)]


SALES = "sales@contoso.test"


@_DB_GATE
@pytest.mark.parametrize(("mode", "read", "want"), [
    ("none", "ok", SALES), ("none", "fails", RAVI), ("short", "ok", RAVI)])
async def test_a_card_send_of_a_rule_draft_with_a_reply_to_goes(
        m, monkeypatch, mode, read, want) -> None:
    """``createReply`` of Outlook wrote the Reply-To of the mail on the draft.
    An unsigned send compares the card with that draft, so in ``none`` mode
    the row holds it and the card send goes. Each other mode, and a failed
    read, keep the sender, as on main."""
    _template(m, monkeypatch, mode)
    left = _sender(m, monkeypatch)
    make = m.box.provider

    def provider() -> Any:
        box = make()
        box.get_draft_recipients = AsyncMock(
            return_value={"to": [SALES], "cc": [], "bcc": []},
            side_effect=RuntimeError("down") if read == "fails" else None)
        return box

    monkeypatch.setattr(m.box, "provider", provider)
    await _rule(type="REPLY", content="Thanks.")(m, monkeypatch)
    [row] = _drafts(m)
    with m.admin.connect() as c:
        people = c.execute(text("SELECT to_addresses FROM email_messages"
                                " WHERE id = CAST(:i AS uuid)"), {"i": row.id}).scalar_one()
    assert drafting._draft_addresses(people) == [want]
    if read == "ok":
        async with _as_member(m):
            card = await drafting.draft_seal(account_id=m.aid, draft_id=row.id, user=m.me)
        await _send(m, row.id, to=[want], text_digest=card["text_digest"])
        assert left == [_signed("Thanks.", _FORM[mode])]


# ── task 6608: a name inside a sentence is not a signature ──────────────────

_CALL = "Asha Rao will call you at five."
#: The digest of ``_CALL`` with the subject "Quote" that main (``ee325eb1d6``)
#: gave, for a signature that is only a name.
_CALL_SEAL = "cc8c8c7744a2268660c3212a6c5940513497e454f0b4c0ebefabfa039e099a93"


def _name_box(m: SimpleNamespace, mp: pytest.MonkeyPatch, pasted: bool) -> str:
    """A mailbox whose signature is only a name, or whose compact form is one.
    Answers the signature of new mail."""
    if not pasted:
        fields = {"name": "Asha Rao", "email": "asha@example.com"}
        _template(m, mp, "short")
        with m.admin.begin() as c:
            c.execute(text("UPDATE email_signature_settings SET fields = CAST(:f AS jsonb)"
                           " WHERE account_id = CAST(:a AS uuid)"),
                      {"f": json.dumps(fields), "a": m.aid})
        return signature_render.render("classic", fields)[1]
    with m.admin.begin() as c:
        c.execute(text("INSERT INTO email_assistant_settings (account_id, organization_id,"
                       " signature) VALUES (CAST(:a AS uuid), CAST(:o AS uuid), 'Asha Rao')"),
                  {"a": m.aid, "o": m.org})
    return "Asha Rao"


def _schedule(m: SimpleNamespace, local: str, people: dict[str, list[str]], seal: str,
              subject: str) -> None:
    """The row that ``schedule_draft`` writes, due one minute ago."""
    with m.admin.begin() as c:
        c.execute(text(
            "INSERT INTO email_scheduled_sends (organization_id, account_id, draft_id,"
            " owner_email, send_at, expect, subject) VALUES (CAST(:o AS uuid),"
            " CAST(:a AS uuid), CAST(:d AS uuid), :w, now() - interval '1 minute',"
            " CAST(:e AS jsonb), :s)"),
            {"o": m.org, "a": m.aid, "d": local, "w": m.owner, "s": subject,
             "e": json.dumps({**people, "text_digest": seal})})


PASTED = pytest.mark.parametrize("pasted", [True, False], ids=["pasted", "layout"])


@_DB_GATE
@PASTED
@pytest.mark.parametrize("path", ["card", "schedule"])
async def test_a_card_and_a_schedule_of_main_send_a_name_in_a_sentence(
        m, monkeypatch, path, pasted) -> None:
    """The draft, its card and its schedule are from before the release, so the
    row holds no signature and the digest is one of main. Each one sends the
    approved words, and one signature under them. Another text does not go."""
    from gateway.routes.email.automation import send_later

    want = f"{_CALL}\n\n{_name_box(m, monkeypatch, pasted)}"
    left = _sender(m, monkeypatch)
    monkeypatch.setattr(core, "provider_session", _attachment_provider.draft_session)
    m.box.live["d-1"] = _CALL
    local = await _write(m, "new", body=_CALL)
    people = {**NOBODY, "to": [RAVI]}
    async with _as_member(m):
        assert await held_card.seal_of(m.owner, m.aid, local) == _CALL_SEAL
    if path == "card":
        rec = {"kind": "draft", "account_id": m.aid, "draft_id": local, "held": people,
               "seal": _CALL_SEAL}
        async with _as_member(m):
            await held_card._act_draft(rec, people, BackgroundTasks(), m.me)
        assert left == [want]
        return
    # A stored row of main, as ``schedule_draft`` wrote it.
    _schedule(m, local, people, _CALL_SEAL, "Quote")

    async def member(_owner: str, _org: str) -> Any:
        return m.me

    monkeypatch.setattr(send_later, "_member", member)
    async with _as_member(m):
        [row] = await send_later._claim(m.org)
        # An edit of the text after the schedule still stops the send.
        with m.admin.begin() as c:
            c.execute(text("UPDATE email_messages SET body_text = 'Lee will call.'"
                           " WHERE id = CAST(:i AS uuid)"), {"i": local})
        why, _tasks = await send_later._send_one(m.org, row)
        assert "changed after it was scheduled" in str(why) and left == []
        with m.admin.begin() as c:
            c.execute(text("UPDATE email_messages SET body_text = :b"
                           " WHERE id = CAST(:i AS uuid)"), {"b": _CALL, "i": local})
        why, _tasks = await send_later._send_one(m.org, row)
    assert why is None
    assert left == [want]


@_DB_GATE
@PASTED
async def test_a_draft_with_a_name_in_a_sentence_gets_one_signature_over_its_saves(
        m, monkeypatch, pasted) -> None:
    """The first save signs the text. The next saves and the send add none."""
    want = f"{_CALL}\n\n{_name_box(m, monkeypatch, pasted)}"
    left = _sender(m, monkeypatch)
    await _save(m, to=[RAVI], subject="Quote", body=_CALL)
    for _ in range(2):
        [row] = _drafts(m)
        assert row.body_text == want
        await _save(m, draft_id=row.id, to=[RAVI], subject="Quote", body=row.body_text)
    # A client that sends its own unsigned text again gets the one form.
    await _save(m, draft_id=row.id, to=[RAVI], subject="Quote", body=_CALL)
    [row] = _drafts(m)
    await _send(m, row.id)
    assert left == [want]


# ── SG-3d: a draft from before an edit of the signature ─────────────────────

_NEW_FIELDS = {**_FIELDS, "title": "Head of Sales", "phone": "+91 98450 99999"}
_NEW_FULL = signature_render.render("classic", _NEW_FIELDS)[1]
_NEW_SHORT = signature_render.render("compact", _NEW_FIELDS)[1]


async def _edit(m: SimpleNamespace, **over: Any) -> dict[str, Any]:
    """The member saves the signature through the real route."""
    async with _as_member(m):
        return await signature_settings.put_signature_settings(
            signature_settings.SignatureSettingsRequest(**{
                "account_id": m.aid, "mode": "template", "layout": "classic",
                "fields": dict(_NEW_FIELDS), "reply_mode": "full", **over}), user=m.me)


def _pasted(m: SimpleNamespace, signature: str) -> None:
    with m.admin.begin() as c:
        c.execute(text("INSERT INTO email_assistant_settings (account_id, organization_id,"
                       " signature) VALUES (CAST(:a AS uuid), CAST(:o AS uuid), :s)"),
                  {"a": m.aid, "o": m.org, "s": signature})


_EDITS = {
    "fields": {},
    "layout": {"layout": "minimal", "fields": {**_FIELDS, "company": "Contoso Ltd"}},
    "to-custom": {"mode": "custom"},
    "then-short": {"reply_mode": "short"},
    "then-none": {"reply_mode": "none"},
}


@_DB_GATE
@pytest.mark.parametrize("edit", list(_EDITS))
@pytest.mark.parametrize("was", ["full", "short"])
async def test_a_draft_from_before_an_edit_goes_with_the_one_signature_it_shows(
        m, monkeypatch, was, edit) -> None:
    """The draft, a save after the edit and the send keep the text that the
    member sees. A new reply carries the new signature."""
    _template(m, monkeypatch, was)
    _pasted(m, "Asha, by hand")
    left = _sender(m, monkeypatch)
    await _draft_reply_signed(m, monkeypatch)
    [row] = _drafts(m)
    want = _signed("Drafted.", _FORM[was])
    assert row.body_text == want
    await _edit(m, **{"reply_mode": was, **_EDITS[edit]})
    await _save(m, draft_id=row.id, to=[RAVI], subject="Re: Quote", body=want)
    [saved] = _drafts(m)
    assert (saved.id, saved.body_text) == (row.id, want)
    await _send(m, row.id)
    assert left == [want]


@_DB_GATE
async def test_a_mail_of_the_full_composer_from_before_an_edit_has_one_signature(
        m, monkeypatch) -> None:
    """``POST /email/send`` on the real rows: the window opened before the edit."""
    from gateway.routes.email.transport import send as send_mod

    _template(m, monkeypatch, "full")
    provider = SimpleNamespace(send_message=AsyncMock(return_value="sent-1"))

    put_sender(monkeypatch, send_mod, provider)
    await _edit(m)
    for form in (_FULL, _NEW_FULL, ""):
        async with _as_member(m):
            await send_mod.send_email(send_mod.SendEmailRequest(
                account_id=m.aid, to=[RAVI], subject="Quote",
                body_text=_signed("Hi.", form)), BackgroundTasks(), user=m.me)
    assert [c.kwargs["body_text"] for c in provider.send_message.await_args_list] == [
        _signed("Hi.", _FULL), _signed("Hi.", _NEW_FULL), _signed("Hi.", _NEW_FULL)]


@_DB_GATE
async def test_a_draft_goes_with_its_signature_after_three_edits(
        m, monkeypatch) -> None:
    _template(m, monkeypatch, "full")
    left = _sender(m, monkeypatch)
    await _draft_reply_signed(m, monkeypatch)
    [row] = _drafts(m)
    for n in range(3):
        await _edit(m, fields={**_FIELDS, "title": f"Title {n}"})
    async with _as_member(m):
        got = await assistant.get_assistant_settings(account_id=m.aid, user=m.me)
        # The PUT of the free signature answers with the same list.
        put = await assistant.put_assistant_settings(assistant.AssistantSettingsModel(
            account_id=m.aid, signature="Asha, by hand"), user=m.me)
    assert _FULL in got["signature_texts_earlier"]
    assert _SHORT in got["signature_texts_earlier"]
    assert put["signature_texts_earlier"] == got["signature_texts_earlier"]
    assert _FULL not in got["signature_texts_held"]
    await _send(m, row.id)
    assert left == [_signed("Drafted.", _FULL)]


async def _send_later(m: SimpleNamespace, mp: pytest.MonkeyPatch, local: str,
                      people: dict[str, list[str]], seal: str) -> None:
    from gateway.routes.email.automation import send_later

    _schedule(m, local, people, seal, "Re: Quote")
    mp.setattr(send_later, "_member", AsyncMock(return_value=m.me))
    async with _as_member(m):
        [due] = await send_later._claim(m.org)
        why, _tasks = await send_later._send_one(m.org, due)
    assert why is None


@_DB_GATE
@pytest.mark.parametrize("path", ["card", "schedule"])
@pytest.mark.parametrize("was", ["full", "short"])
async def test_a_card_and_a_schedule_from_before_an_edit_go(m, monkeypatch, was, path) -> None:
    """The member approved the text with the old signature, and that text goes."""
    _template(m, monkeypatch, was)
    left = _sender(m, monkeypatch)
    monkeypatch.setattr(core, "provider_session", _attachment_provider.draft_session)
    await _draft_reply_signed(m, monkeypatch)
    [row] = _drafts(m)
    people = {**NOBODY, "to": [RAVI]}
    async with _as_member(m):
        seal = await held_card.seal_of(m.owner, m.aid, row.id)
    await _edit(m, reply_mode=was)
    if path == "card":
        async with _as_member(m):
            await held_card._act_draft(
                {"kind": "draft", "account_id": m.aid, "draft_id": row.id,
                 "held": people, "seal": seal}, people, BackgroundTasks(), m.me)
    else:
        await _send_later(m, monkeypatch, row.id, people, seal)
    assert left == [_signed("Drafted.", _FORM[was])]


_ANSWERS: dict[str, dict[str, Any]] = {
    "reply": {"kind": "reply"},
    "reply-all": {"kind": "reply", "cc": ["lee@example.com"]},
    "forward": {"kind": "forward"},
}


@_DB_GATE
@pytest.mark.parametrize("fields", [{"name": "Asha Rao", "title": "Sales Lead"}, _FIELDS],
                         ids=["two", "four"])
@pytest.mark.parametrize("path", ["send", "later", "composer"])
@pytest.mark.parametrize("answer", list(_ANSWERS))
async def test_a_compact_signature_from_before_an_edit_goes_once(
        m, monkeypatch, answer, path, fields) -> None:
    """``reply_mode`` ``short``: the save signs the text, the member edits the
    signature, and the text and the HTML carry the old compact form once."""
    from gateway.routes.email.transport import send as send_mod

    _template(m, monkeypatch, "short")
    await _edit(m, fields=fields, reply_mode="short")
    form, short = signature_render.render("compact", fields)
    left, extra = _sender(m, monkeypatch), _ANSWERS[answer]
    people = {**NOBODY, "to": [RAVI], "cc": extra.get("cc", [])}
    sent: list[dict[str, Any]] = []
    make = m.box.provider

    def provider() -> Any:
        box = make()
        write = box.update_draft.side_effect

        async def update(pmid: str, **kw: Any) -> str:
            sent.append(kw)
            return await write(pmid, **kw)

        async def send(**kw: Any) -> str:
            sent.append(kw)
            return "sent-1"

        box.update_draft = AsyncMock(side_effect=update)
        box.send_message = AsyncMock(side_effect=send)
        box.get_draft_recipients = AsyncMock(return_value=people)
        return box

    monkeypatch.setattr(m.box, "provider", provider)
    monkeypatch.setattr(core, "provider_session", _attachment_provider.draft_session)
    put_sender(monkeypatch, send_mod, SimpleNamespace(send_message=provider().send_message))
    quote = _FWD if answer == "forward" else _CHAIN
    want = _signed("Hi.", short, quote)
    await _save(m, to=[RAVI], subject="Quote", body=_signed("Hi.", "", quote), **extra)
    [row] = _drafts(m)
    assert row.body_text == want
    async with _as_member(m):
        seal = await held_card.seal_of(m.owner, m.aid, row.id)
    await _edit(m, reply_mode="short")
    await _save(m, draft_id=row.id, to=[RAVI], subject="Quote", body=want, **extra)
    [row] = _drafts(m)
    assert row.body_text == want
    sent.clear()
    if path == "send":
        await _send(m, row.id)
    elif path == "later":
        await _send_later(m, monkeypatch, row.id, people, seal)
    else:
        async with _as_member(m):
            await send_mod.send_email(send_mod.SendEmailRequest(
                account_id=m.aid, to=[RAVI], subject="Quote", body_text=want, **extra),
                BackgroundTasks(), user=m.me)
    if path != "composer":
        assert left == [want]
    [mail] = [kw for kw in sent if kw.get("body_html")]
    assert mail["body_text"] == want
    assert mail["body_html"].count(form) == 1
    assert mail["body_html"].count('role="presentation"') == 1
    assert mail["body_html"].index(form) < mail["body_html"].index("Can you check?")


@_DB_GATE
async def test_an_old_signature_in_the_quote_only_never_drops_the_new_one(
        m, monkeypatch) -> None:
    _template(m, monkeypatch, "full")
    left = _sender(m, monkeypatch)
    await _edit(m)
    quote = "Von: Asha\nGesendet: Montag\nAn: Ravi\nBetreff: Quote\n\nHi.\n\n" + _FULL
    await _save(m, to=[RAVI], subject="Quote", body=f"Fine.\n\n{quote}")
    [row] = _drafts(m)
    await _send(m, row.id)
    assert left[0].count(_NEW_FULL) == 1 and _FULL in left[0]


#: A pasted signature with a table, a link and an image, and one of 40 KB.
_TABLE = ('<table cellpadding="0"><tr><td><img src="https://img.example.com/logo.png" width="80"'
          ' alt=""></td><td><b>Asha Rao</b><br>Sales Lead<br><a href="https://example.com/asha">'
          'www.example.com</a></td></tr></table>')
_OLD_PASTED = {
    "table": _TABLE,
    "large": _TABLE.replace("/asha", "/" + "a" * 40_000),
    "plain": "Asha Rao\nSales & Service\n+91 98450 12345",
}
_NOW_PASTED = "<b>Asha Rao</b><br>Head of Sales"


async def _paste(m: SimpleNamespace, signature: str) -> None:
    """The member saves the pasted signature through the real route."""
    async with _as_member(m):
        out = await assistant.put_assistant_settings(assistant.AssistantSettingsModel(
            account_id=m.aid, signature=signature), user=m.me)
    assert (out["signature"], out["signature_removed"]) == (signature, [])


def _wire_mail(m: SimpleNamespace, mp: pytest.MonkeyPatch,
               people: dict[str, list[str]]) -> list[dict[str, Any]]:
    """Each body that a provider of the box gets, from a draft and from a send."""
    from gateway.routes.email.transport import send as send_mod

    sent: list[dict[str, Any]] = []
    make = m.box.provider

    def provider() -> Any:
        box = make()
        write = box.update_draft.side_effect

        async def update(pmid: str, **kw: Any) -> str:
            sent.append(kw)
            return await write(pmid, **kw)

        async def send(**kw: Any) -> str:
            sent.append(kw)
            return "sent-1"

        box.update_draft = AsyncMock(side_effect=update)
        box.send_message = AsyncMock(side_effect=send)
        box.get_draft_recipients = AsyncMock(return_value=people)
        # A send signs in with the real helper (EM-T4a-4). No test reaches Microsoft.
        box.authenticate = AsyncMock(return_value=True)
        box.credentials_dirty = lambda: False
        return box

    mp.setattr(m.box, "provider", provider)
    mp.setattr(core, "provider_session", _attachment_provider.draft_session)
    put_sender(mp, send_mod, provider())
    return sent


@_DB_GATE
@pytest.mark.parametrize("old", list(_OLD_PASTED))
@pytest.mark.parametrize("path", ["send", "later", "card", "composer"])
@pytest.mark.parametrize("on", ["", "*"], ids=["off", "on"])
async def test_a_draft_from_before_an_edit_of_a_pasted_signature(
        m, monkeypatch, on, path, old) -> None:
    """SG-3e, the full way: paste A, draft, edit to B, save, and send. On, the
    text and the HTML hold A once and no B. Off, the mail holds both, as before,
    and the save and the seal change as before."""
    from gateway.routes.email.transport import send as send_mod

    monkeypatch.setattr(get_settings(), "email_signature_templates_orgs", "*")
    monkeypatch.setattr(get_settings(), "email_signature_earlier_custom_orgs", on)
    people = {**NOBODY, "to": [RAVI]}
    left = _sender(m, monkeypatch)
    sent = _wire_mail(m, monkeypatch, people)
    form = _OLD_PASTED[old]
    await _paste(m, form)
    signed = _signed("Hi.", signature_text(form), _CHAIN)
    await _save(m, to=[RAVI], subject="Re: Quote", body=_signed("Hi.", "", _CHAIN))
    [row] = _drafts(m)
    assert row.body_text == signed
    async with _as_member(m):
        seal = await held_card.seal_of(m.owner, m.aid, row.id)
    await _paste(m, _NOW_PASTED)
    if on:
        await _save(m, draft_id=row.id, to=[RAVI], subject="Re: Quote", body=signed)
        assert [d.body_text for d in _drafts(m)] == [signed]
    sent.clear()
    if path == "composer":
        async with _as_member(m):
            await send_mod.send_email(send_mod.SendEmailRequest(
                account_id=m.aid, to=[RAVI], subject="Re: Quote", body_text=signed),
                BackgroundTasks(), user=m.me)
    elif path == "send" or not on:
        await _send(m, row.id)
    elif path == "later":
        await _send_later(m, monkeypatch, row.id, people, seal)
    else:
        async with _as_member(m):
            await held_card._act_draft(
                {"kind": "draft", "account_id": m.aid, "draft_id": row.id,
                 "held": people, "seal": seal}, people, BackgroundTasks(), m.me)
    [mail] = [kw for kw in sent if kw.get("body_html")]
    now = signature_text(_NOW_PASTED)
    if not on:
        assert mail["body_text"].count(now) == 1 and mail["body_html"].count(_NOW_PASTED) == 1
        return
    if path != "composer":
        assert left == [signed]
    html = signature_html(form)
    assert mail["body_text"] == signed and now not in signed
    assert mail["body_html"].count(html) == 1 and "Head of Sales" not in mail["body_html"]
    assert mail["body_html"].index(html) < mail["body_html"].index("Can you check?")


@_DB_GATE
@pytest.mark.parametrize("logo", ["", '<img src="https://img.example.com/7.png">'],
                         ids=["text", "logo"])
async def test_a_typed_sign_off_gets_the_signature_of_now(m, monkeypatch, logo) -> None:
    """The old pasted signature was a sign-off. The member and the AI write the
    same lines in a new mail, and that mail is not signed yet."""
    from gateway.routes.email.transport import send as send_mod

    monkeypatch.setattr(get_settings(), "email_signature_templates_orgs", "*")
    monkeypatch.setattr(get_settings(), "email_signature_earlier_custom_orgs", "*")
    sent = _wire_mail(m, monkeypatch, {**NOBODY, "to": [RAVI]})
    await _paste(m, f"<p>Best regards,</p><p>Ravi Kumar</p>{logo}")
    await _paste(m, _NOW_PASTED)
    now, body = signature_text(_NOW_PASTED), "Yes, Monday works.\n\nBest regards,\nRavi Kumar"
    async with _as_member(m):
        await send_mod.send_email(send_mod.SendEmailRequest(
            account_id=m.aid, to=[RAVI], subject="Re: Quote", body_text=body),
            BackgroundTasks(), user=m.me)
    [mail] = sent
    assert mail["body_text"] == _signed(body, now)
    assert mail["body_html"].count(_NOW_PASTED) == 1 and "7.png" not in mail["body_html"]
    out = await _draft_reply_signed(m, monkeypatch, body)
    assert out["draft"] == _signed(body, now)


@_DB_GATE
async def test_known_limit_an_edit_of_a_pasted_signature_gives_a_draft_two(
        m, monkeypatch) -> None:
    """As on main while ``EMAIL_SIGNATURE_EARLIER_CUSTOM_ORGS`` is off. A
    signature of one line stays a limit with the flag on too: no renderer
    joined it, so it can be the last line of a text."""
    monkeypatch.setattr(get_settings(), "email_signature_templates_orgs", "*")
    monkeypatch.setattr(get_settings(), "email_signature_earlier_custom_orgs", "*")
    left = _sender(m, monkeypatch)
    _pasted(m, "Asha | Old")
    await _drafts_save(m, monkeypatch)
    [row] = _drafts(m)
    await _paste(m, "Asha | New")
    await _send(m, row.id)
    assert left == ["Edited.\n\nAsha | Old\n\nAsha | New"]
