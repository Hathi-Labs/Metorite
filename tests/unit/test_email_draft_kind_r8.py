"""A stored draft records what it is: new mail, a reply or a forward (SG-5b, R8).

Spec: ``email_app_master_plan.md`` §23.3.6 decisions 4 to 6 (task 2513, part 1).
``email_messages.draft_kind`` holds ``new``, ``reply`` or ``forward``, and NULL
means "not recorded". No code reads it yet, so no mail changes.

The real routes and the real SQL run against the promoted two-org catalog of
``test_h3_rls_promotion_rehearsal``, under FORCE RLS, as ``acb_app_h3rls``
(NOSUPERUSER, NOBYPASSRLS). The provider is a fake, so no mail leaves. With no
``TENANT_LADDER_DATABASE_URL`` the database half skips, and a skip is no pass.

Mutations this file catches (R7):

* a call of ``_upsert_local_draft`` with no ``kind=`` ->
  ``test_each_call_names_the_kind``;
* the synced INSERT or ``_SYNCED_COLUMNS`` names the column ->
  ``test_the_sync_never_names_the_column``;
* the upsert writes ``EXCLUDED.draft_kind`` with no COALESCE ->
  ``test_a_save_with_no_kind_keeps_the_kind``;
* the PUT rule gives ``new`` to an update by ``draft_id`` ->
  ``test_an_edit_and_a_narrowed_save_keep_reply``;
* ``_EMPTY_OTHER_MAIL`` leaves the kind of the old draft ->
  ``test_a_new_mail_in_the_row_clears_the_kind``.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_draft_kind_r8.py -v -rs
"""

# ruff: noqa: F811 -- `promoted` and `app_engine` are fixtures of an import.
from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

pytest.importorskip("sqlalchemy")

from email_ingestion import persist
from gateway.routes.email.automation import actions, drafting, held_card, reply_card
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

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


# ── the two source scans, with no database ──────────────────────────────────


def _calls_with_no_kind(source: str) -> tuple[int, list[int]]:
    """How many calls of ``_upsert_local_draft`` *source* holds, and the line
    of each one that passes no ``kind=``."""
    calls = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)
             and getattr(n.func, "id", getattr(n.func, "attr", "")) == "_upsert_local_draft"]
    return len(calls), [c.lineno for c in calls if "kind" not in {k.arg for k in c.keywords}]


def test_each_call_names_the_kind() -> None:
    found, bad = 0, []
    for path in sorted((ROOT / "apps").rglob("*.py")):
        source = path.read_text(encoding="utf-8-sig")
        if "_upsert_local_draft(" not in source:
            continue
        calls, lines = _calls_with_no_kind(source)
        found += calls
        bad += [f"{path.relative_to(ROOT)}:{line}" for line in lines]
    assert found >= 4, "the scan no longer finds the writers of a draft"
    assert not bad, f"pass kind= (new, reply, forward or None): {bad}"


def test_the_scan_finds_a_call_with_no_kind() -> None:
    planted = "async def f():\n    await d._upsert_local_draft(db, 'a', 'p', subject='s')\n"
    assert _calls_with_no_kind(planted) == (1, [2])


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
    monkeypatch.setattr(reply_card, "provider_session", drafting.provider_session)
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
            done = await actions._apply_rule_actions(
                db, m.box.provider(), m.mail, "i-1", [action],
                {"from": RAVI, "subject": "Quote", "body": "Can you check?",
                 "thread_id": "t-r", "self": m.owner},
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
