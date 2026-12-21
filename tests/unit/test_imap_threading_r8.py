"""R8 for IMAP threading (task 5648, §25, D-EM-76).

Each test runs on a real Postgres, under FORCE RLS, as the role
``acb_app_h3rls`` (NOSUPERUSER, NOBYPASSRLS), through
``persist.upsert_message``, the one ingest seam, and through
``scripts/rethread_imap_mail.py`` with a stand-in for the IMAP server.

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=<n>
    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_imap_threading_r8.py -v -rs
"""
from __future__ import annotations

import importlib.util
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from acb_common.settings import get_settings
from email_ingestion.persist import upsert_message
from email_ingestion.providers.base import EmailAddress, EmailMessage
from sqlalchemy import text

from tests.unit.test_email_scheduler_tenancy import _assert_non_priv
from tests.unit.test_gmail_send_and_drafts import _as_member
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "rethread_imap_mail", ROOT / "scripts" / "rethread_imap_mail.py")
rethread = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rethread)


def test_migration_677_adds_the_column() -> None:
    """Found by CONTENT, never by number (R1)."""
    hits = [p for p in (ROOT / "infra" / "postgres").glob("*.sql")
            if "ADD COLUMN IF NOT EXISTS thread_refs TEXT[]" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1
    assert "SET lock_timeout" in hits[0].read_text(encoding="utf-8")


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "email_imap_threading_orgs", value)


def _box(p: Any, org: str, provider: str = "imap") -> SimpleNamespace:
    owner = f"imt-{uuid.uuid4().hex[:8]}@imt.test"
    with p.admin_engine.begin() as c:
        aid = str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, sync_enabled, initial_sync_done, "
            "organization_id) VALUES (:u, :pr, :u, 'x', true, true, "
            "CAST(:o AS uuid)) RETURNING id"),
            {"u": owner, "pr": provider, "o": org}).scalar_one())
    return SimpleNamespace(p=p, admin=p.admin_engine, org=org, aid=aid)


def _drop(*boxes: SimpleNamespace) -> None:
    for m in boxes:
        with m.admin.begin() as c:
            for t in ("email_thread_status", "email_ai_drafts", "email_messages"):
                c.execute(text(f"DELETE FROM {t} WHERE account_id = CAST(:a AS uuid)"),
                          {"a": m.aid})
            c.execute(text("DELETE FROM email_accounts WHERE id = CAST(:a AS uuid)"),
                      {"a": m.aid})


_T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def _msg(uid: str, mid: str | None, refs: list[str] | None, day: int,
         folder: str = "INBOX") -> EmailMessage:
    return EmailMessage(
        provider_message_id=uid, thread_id=mid, internet_message_id=mid,
        folder=folder, subject="Re: quote", body_text="hello",
        from_address=EmailAddress(name="C", email="c@customer.example"),
        to_addresses=[EmailAddress(name="M", email="m@member.example")],
        received_at=_T0 + timedelta(days=day), thread_refs=refs)


async def _put(m: SimpleNamespace, msg: EmailMessage) -> bool:
    async with _as_member(m), tenant_session(m.org) as db:
        wrote = await upsert_message(db, m.aid, msg)
        await db.commit()
    return wrote


def _threads(m: SimpleNamespace) -> dict[str, str]:
    with m.admin.connect() as c:
        rows = c.execute(text(
            "SELECT provider_message_id, thread_id FROM email_messages "
            "WHERE account_id = CAST(:a AS uuid)"), {"a": m.aid}).fetchall()
    return {r.provider_message_id: r.thread_id for r in rows}


def _status(m: SimpleNamespace, thread: str, last_pid: str) -> None:
    with m.admin.begin() as c:
        c.execute(text(
            "INSERT INTO email_thread_status (account_id, thread_id, status, "
            "last_message_id, last_message_at, organization_id) SELECT "
            "account_id, :t, 'AWAITING_REPLY', id, received_at, organization_id "
            "FROM email_messages WHERE account_id = CAST(:a AS uuid) "
            "AND provider_message_id = :p"), {"a": m.aid, "t": thread, "p": last_pid})


def _status_rows(m: SimpleNamespace) -> dict[str, str]:
    with m.admin.connect() as c:
        rows = c.execute(text(
            "SELECT s.thread_id, e.provider_message_id FROM email_thread_status s "
            "JOIN email_messages e ON e.id = s.last_message_id "
            "WHERE s.account_id = CAST(:a AS uuid)"), {"a": m.aid}).fetchall()
    return {r.thread_id: r.provider_message_id for r in rows}


async def test_a_conversation_with_a_late_parent_is_one_thread(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """The original, a reply, a reply to the reply, and a parent that arrives
    after a reply that named only it. Its status row follows (§25.4)."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, promoted.org_b)
    m = _box(promoted, promoted.org_b)
    try:
        await _put(m, _msg("3", "<C@x>", ["<A@x>", "<B@x>"], 3))
        await _put(m, _msg("4", "<D@x>", ["<B@x>"], 4))  # a cut References
        assert _threads(m) == {"3": "a@x", "4": "b@x"}
        _status(m, "b@x", "4")
        await _put(m, _msg("2", "<B@x>", ["<A@x>"], 2))  # the late parent
        await _put(m, _msg("1", "<A@x>", [], 1))
        assert set(_threads(m).values()) == {"a@x"}
        assert _status_rows(m) == {"a@x": "4"}
        with m.admin.connect() as c:
            refs = c.execute(text(
                "SELECT thread_refs FROM email_messages WHERE account_id = "
                "CAST(:a AS uuid) AND provider_message_id = '3'"),
                {"a": m.aid}).scalar_one()
        assert refs == ["<A@x>", "<B@x>"]
    finally:
        _drop(m)


async def test_a_reply_takes_the_thread_of_its_stored_reference(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Rule 2 (verify D2): D names only B, and B is stored in the thread of
    A. So D joins the thread of A, not a thread of its own."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, promoted.org_b)
    m = _box(promoted, promoted.org_b)
    try:
        await _put(m, _msg("1", "<A@x>", [], 1))
        await _put(m, _msg("2", "<B@x>", ["<A@x>"], 2))
        await _put(m, _msg("4", "<D@x>", ["<B@x>"], 4))
        assert _threads(m) == {"1": "a@x", "2": "a@x", "4": "a@x"}
    finally:
        _drop(m)


async def test_a_re_sync_keeps_the_thread(promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    _flag(monkeypatch, promoted.org_b)
    m = _box(promoted, promoted.org_b)
    try:
        await _put(m, _msg("2", "<B@x>", ["<A@x>"], 2))
        with m.admin.begin() as c:  # as the job leaves it
            c.execute(text("UPDATE email_messages SET thread_id = 'joined' "
                           "WHERE account_id = CAST(:a AS uuid)"), {"a": m.aid})
        assert await _put(m, _msg("2", "<B@x>", ["<A@x>"], 2)) is False
        assert _threads(m) == {"2": "joined"}
    finally:
        _drop(m)


async def test_the_flag_off_keeps_the_thread_of_before(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    _flag(monkeypatch, "")
    m = _box(promoted, promoted.org_b)
    try:
        await _put(m, _msg("1", "<A@x>", [], 1))
        await _put(m, _msg("2", "<B@x>", ["<A@x>"], 2))
        assert _threads(m) == {"1": "<A@x>", "2": "<B@x>"}
    finally:
        _drop(m)


async def test_outlook_keeps_its_provider_thread(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    _flag(monkeypatch, "*")
    m = _box(promoted, promoted.org_b, provider="microsoft")
    try:
        msg = _msg("AAMk1", "<B@x>", None, 2)
        msg.thread_id = "conv-1"
        await _put(m, msg)
        assert _threads(m) == {"AAMk1": "conv-1"}
    finally:
        _drop(m)


async def test_reply_zero_sees_the_customer_answer(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """In place of the local-stack check (§25.5): the member's sent mail has
    a status row. The customer's answer joins its thread, so the row names a
    message that is no longer the latest, and Reply Zero determines it again."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, promoted.org_b)
    m = _box(promoted, promoted.org_b)
    try:
        await _put(m, _msg("s1", "<Q@member.example>", [], 1, folder="SENT"))
        _status(m, "q@member.example", "s1")
        await _put(m, _msg("9", "<R@customer.example>", ["<Q@member.example>"], 2))
        assert set(_threads(m).values()) == {"q@member.example"}
        with m.admin.connect() as c:
            latest = c.execute(text(
                "SELECT e.provider_message_id FROM email_messages e WHERE "
                "e.account_id = CAST(:a AS uuid) AND e.thread_id = 'q@member.example' "
                "ORDER BY e.received_at DESC LIMIT 1"), {"a": m.aid}).scalar_one()
        assert latest == "9" and _status_rows(m) == {"q@member.example": "s1"}
    finally:
        _drop(m)


def _legacy(m: SimpleNamespace, rows: list[tuple[str, str, int]]) -> None:
    """Rows as the parse of before stored them: no references, own thread."""
    with m.admin.begin() as c:
        for pid, mid, day in rows:
            c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, "
                "internet_message_id, thread_id, folder, subject, from_address, "
                "to_addresses, received_at, organization_id) VALUES "
                "(CAST(:a AS uuid), :p, :mid, :mid, 'inbox', 'S', '{}'::jsonb, "
                "'[]'::jsonb, :at, CAST(:o AS uuid))"),
                {"a": m.aid, "p": pid, "mid": mid, "at": _T0 + timedelta(days=day),
                 "o": m.org})


_SERVER = {"1": ("<A@x>", []), "2": ("<B@x>", ["<A@x>"]),
           "3": ("<C@x>", ["<A@x>", "<B@x>"]), "4": ("<Z@x>", []),
           "5": ("<OTHER@x>", ["<A@x>"])}  # a new UIDVALIDITY: another mail


async def _fake_fetch(org: str, aid: str, pids: list[str]) -> dict[str, Any]:
    return {p: _SERVER[p] for p in pids if p in _SERVER}


async def test_the_job_joins_once_and_stays_in_its_tenant(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    _flag(monkeypatch, promoted.org_b)
    m = _box(promoted, promoted.org_b)
    other = _box(promoted, promoted.org_a)
    rows = [("1", "<A@x>", 1), ("2", "<B@x>", 2), ("3", "<C@x>", 3),
            ("4", "<Z@x>", 4), ("5", "<E@x>", 5)]
    try:
        _legacy(m, rows)
        _legacy(other, rows)
        _status(m, "<C@x>", "3")
        before_other = _threads(other)
        async with _as_member(m):
            refused = await rethread.run_org(promoted.org_a, apply=True,
                                             max_mails=100, fetch=_fake_fetch)
            dry = await rethread.run_org(promoted.org_b, apply=False,
                                         max_mails=100, fetch=_fake_fetch)
        assert refused.get("refused")
        assert _threads(m)["3"] == "<C@x>", "a dry run writes nothing"
        assert "join=waits" in dry["lines"][0]
        async with _as_member(m):
            got = await rethread.run_org(promoted.org_b, apply=True,
                                         max_mails=100, fetch=_fake_fetch)
        assert "moved=5" in got["lines"][0], got
        assert "no_answer=1" in got["lines"][0], "mail 5 named another id"
        assert _threads(m) == {"1": "a@x", "2": "a@x", "3": "a@x",
                               "4": "z@x", "5": "e@x"}
        assert _status_rows(m) == {"a@x": "3"}
        async with _as_member(m):
            again = await rethread.run_org(promoted.org_b, apply=True,
                                           max_mails=100, fetch=_fake_fetch)
        assert "moved=0" in again["lines"][0] and "read=0" in again["lines"][0]
        assert _threads(other) == before_other, "the other org is untouched"
        with m.admin.connect() as c:
            assert c.execute(text(
                "SELECT count(*) FROM email_messages WHERE account_id = "
                "CAST(:a AS uuid) AND thread_refs IS NOT NULL"),
                {"a": other.aid}).scalar_one() == 0
    finally:
        _drop(m, other)


async def test_a_reused_uid_never_keeps_the_thread_of_its_old_mail(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Merge with task 6029: a UID that names ANOTHER mail after the server
    built the folder again empties the row first. The new mail then takes
    its own thread, never the joined thread of the old mail."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, promoted.org_b)
    m = _box(promoted, promoted.org_b)
    try:
        await _put(m, _msg("7", "<R@x>", ["<Q@x>"], 1))
        assert _threads(m) == {"7": "q@x"}
        await _put(m, _msg("7", "<R@x>", ["<Q@x>"], 1))  # a plain re-sync
        assert _threads(m) == {"7": "q@x"}
        other = _msg("7", "<N@x>", [], 2)
        other.provider_id_reusable = True
        await _put(m, other)
        assert _threads(m) == {"7": "n@x"}, "the old mail's thread stayed"
    finally:
        _drop(m)


async def test_two_side_rows_on_one_target_keep_the_newest(
        promoted, app_engine, monkeypatch, tmp_path):  # noqa: F811
    """Review P1: two old threads with a status row each join one thread.
    The row of the newest message moves, and the other one is deleted, kept
    in the backup file, and counted by the dry run first."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, promoted.org_b)
    m = _box(promoted, promoted.org_b)
    try:
        _legacy(m, [("1", "<A@x>", 1), ("2", "<B@x>", 2)])
        _status(m, "<A@x>", "1")
        _status(m, "<B@x>", "2")
        with m.admin.begin() as c:  # the headers are read already
            c.execute(text("UPDATE email_messages SET thread_refs = CASE "
                           "provider_message_id WHEN '2' THEN ARRAY['<A@x>'] "
                           "ELSE ARRAY[]::text[] END WHERE account_id = "
                           "CAST(:a AS uuid)"), {"a": m.aid})

        async def fetch(org, aid, pids):
            raise AssertionError("no header read is due")

        async with _as_member(m):
            dry = await rethread.run_org(promoted.org_b, apply=False,
                                         max_mails=100, fetch=fetch)
        assert "side_rows_deleted=1" in dry["lines"][0], dry
        assert _status_rows(m) == {"<A@x>": "1", "<B@x>": "2"}, "dry run wrote"
        # A copy that cannot be written rolls the join back (review P2).
        class _Full:
            def write(self, _row):
                raise OSError("disk full")

        with pytest.raises(OSError):
            async with _as_member(m):
                await rethread.run_org(promoted.org_b, apply=True, max_mails=100,
                                       fetch=fetch, backup=_Full())
        assert _status_rows(m) == {"<A@x>": "1", "<B@x>": "2"}, "no row lost"
        assert set(_threads(m).values()) == {"<A@x>", "<B@x>"}
        backup = tmp_path / "kept.jsonl"
        with backup.open("a", encoding="utf-8") as fh:
            async with _as_member(m):
                got = await rethread.run_org(promoted.org_b, apply=True,
                                             max_mails=100, fetch=fetch, backup=fh)
        assert "side_rows_deleted=1" in got["lines"][0], got
        assert _status_rows(m) == {"a@x": "2"}, "the newest row moved"
        kept = backup.read_text(encoding="utf-8").splitlines()
        assert len(kept) == 1 and '"email_thread_status"' in kept[0]
        assert '"<A@x>"' in kept[0]
    finally:
        _drop(m)


async def test_a_reference_that_postgres_refuses_does_not_stop_a_batch(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Review P2 (task 5528): a lone surrogate in References is dropped."""
    from email_ingestion import imap_threads

    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    try:
        _legacy(m, [("1", "<A@x>", 1)])
        async with _as_member(m), tenant_session(m.org) as db:
            n = await imap_threads.store_refs(
                db, m.aid, [("1", "<A@x>")],
                {"1": ("<A@x>", ["<R\udcff@x>", "<Q@x>"])})
            await db.commit()
        assert n == (1, 0)
        with m.admin.connect() as c:
            refs = c.execute(text(
                "SELECT thread_refs FROM email_messages WHERE account_id = "
                "CAST(:a AS uuid)"), {"a": m.aid}).scalar_one()
        assert refs == ["<R@x>", "<Q@x>"]
    finally:
        _drop(m)


async def test_a_thread_that_keeps_a_mail_keeps_its_side_row(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Review P3 (verify, point 5): old thread X still holds a mail and has
    the newer status row, old thread Y has no mail left. Both map to N. X
    keeps its row, and the row of Y moves to N."""
    from email_ingestion import imap_threads

    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    try:
        _legacy(m, [("1", "<Y@x>", 1), ("2", "<X@x>", 2)])
        _status(m, "<Y@x>", "1")
        _status(m, "<X@x>", "2")
        with m.admin.begin() as c:  # mail 1 has left Y; mail 2 stays in X
            c.execute(text("UPDATE email_messages SET thread_id = 'n' WHERE "
                           "account_id = CAST(:a AS uuid) AND provider_message_id "
                           "= '1'"), {"a": m.aid})
        async with _as_member(m), tenant_session(m.org) as db:
            deleted = await imap_threads.carry_many(
                db, m.aid, {"<X@x>": "n", "<Y@x>": "n"})
            await db.commit()
        assert _status_rows(m) == {"<X@x>": "2", "n": "1"}
        assert deleted == []
    finally:
        _drop(m)
