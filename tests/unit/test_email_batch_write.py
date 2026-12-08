"""A batch of mail writes in ONE savepoint, and a slot timeout has text (task 5528).

Found on production, 2026-12-07. Since task 5395 (DIG-NUL), ``_write_messages``
wrote each mail in its own savepoint. A batch of about 1,000 mails then held a
background database slot for about a minute (``pg_stat_activity`` showed
``RELEASE SAVEPOINT sa_savepoint_NNNN``). Other background jobs waited 30 s
on ``acb_common.db._background_slot``, and ``asyncio.wait_for`` raised a
``TimeoutError`` with no text. So each of those jobs logged an empty error.

The rules (R7), and the mutation that turns each one red:

1. ``persist.strip_nul`` removes NUL AND each lone surrogate, through the one
   rule ``acb_common.pg_text.storable(value, replacement="")``.
   Mutation: make ``strip_nul`` return its argument. The strip tests fail.
2. ``scheduler._write_messages`` writes a batch in ONE savepoint. Mutation:
   call ``write(isolate=True, ...)`` on the first pass. The count of
   savepoints is 1 + 500, and the batch tests fail.
3. A batch that the database refuses (``_ROW_ERROR_CODES``) rolls back and
   runs again with a savepoint for each mail. Only the bad mail is lost.
   Mutation: drop the ``except DBAPIError`` retry. The fallback tests fail.
4. ``db._background_slot`` logs ``db.background_slot_timeout`` and raises
   ``BackgroundSlotTimeout``, a ``TimeoutError`` with text. Mutation: drop the
   ``except TimeoutError``. The slot test fails.

R8 (real Postgres, asyncpg, the role ``acb_app_h3rls``, NOSUPERUSER and
NOBYPASSRLS, through ``tenant_session``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_batch_write.py -v -rs
"""
from __future__ import annotations

import asyncio
import uuid
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
import structlog
from acb_common import db as dbmod
from acb_common.db import clear_tenant, release_tenant, tenant_session
from email_ingestion import persist, scheduler
from email_ingestion.persist import strip_nul
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_scheduler_tenancy import (
    _assert_non_priv,
    _purge,
    _seed_account,
)
from tests.unit.test_email_upsert_guard import _Addr, _Msg

# ``promoted`` and ``app_engine`` are used by name for fixture injection.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_NUL = "\x00"
_LONE = "\ud800"
_BATCH = 500
_FLOOR = datetime(2000, 1, 1, tzinfo=UTC)


def _batch(tag: str, *, bad_at: int = 250) -> list[_Msg]:
    """500 mails. The mail at ``bad_at`` holds a NUL in its subject, body and
    sender name. Each mail has its own ids."""
    out = []
    for k in range(_BATCH):
        msg = _Msg(provider_message_id=f"pm-{tag}-{k:03d}",
                   internet_message_id=f"<{tag}-{k}@t5528.test>",
                   subject=f"mail {k}")
        if k == bad_at:
            msg = replace(msg, subject="bad" + _NUL + "mail",
                          body_text="bo" + _NUL + "dy",
                          from_address=_Addr("Na" + _NUL + "me", "f@x.test"))
        out.append(msg)
    return out


# ── 1. the strip, DB-free ───────────────────────────────────────────────────


def test_strip_nul_removes_a_nul_and_a_lone_surrogate():
    value = {"k" + _NUL: ["a" + _LONE + "b", ("c" + _NUL,)], "n": 3}
    assert strip_nul(value) == {"k": ["ab", ("c",)], "n": 3}


def test_strip_nul_is_the_pg_text_rule_with_no_replacement():
    """One rule (task 5528): the chat seam keeps U+FFFD, the mail seam removes."""
    from acb_common.pg_text import REPLACEMENT, storable

    assert storable("a" + _NUL) == "a" + REPLACEMENT
    assert storable("a" + _NUL + _LONE, replacement="") == "a"
    clean = "hello"
    assert strip_nul(clean) is clean


def test_the_params_of_a_mail_hold_no_surrogate():
    msg = _Msg(subject="s" + _LONE, from_address=_Addr("N" + _LONE, "a@x.test"))
    params = persist._message_params("acct", msg)
    assert params["subject"] == "s"
    assert "\\ud800" not in params["from_addr"]
    params["from_addr"].encode("utf-8")  # no lone surrogate is left


# ── 2 and 3. the batch write, DB-free ───────────────────────────────────────


class _Orig(Exception):
    """The driver error of a row that Postgres cannot store (22021)."""

    sqlstate = "22021"


class _Savepoint:
    def __init__(self, db: _FakeDb) -> None:
        self.db = db

    async def __aenter__(self) -> None:
        self.db.savepoints += 1
        self.db.frames.append(list(self.db.rows))

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        snapshot = self.db.frames.pop()
        if exc_type is not None:
            self.db.rows = snapshot  # ROLLBACK TO SAVEPOINT
        return False


class _FakeDb:
    """A session with savepoints. ``rows`` holds the params of each written
    mail, and a rolled-back savepoint takes its rows away."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self.frames: list[list[dict[str, Any]]] = []
        self.savepoints = 0

    def begin_nested(self) -> _Savepoint:
        return _Savepoint(self)

    async def execute(self, *_a: Any, **_k: Any) -> Any:  # pragma: no cover
        raise AssertionError("the batch makes no other statement here")


@pytest.fixture
def fake_upsert(monkeypatch: pytest.MonkeyPatch):
    """The upsert binds the real params. A pid in ``refuse`` raises the error
    of a refused row, as Postgres does for a value it cannot store."""
    refuse: set[str] = set()
    code = {"sqlstate": "22021"}

    async def _upsert(db, account_id, msg, *, reclaim, **kw):
        params = persist._message_params(account_id, msg, **kw)
        if msg.provider_message_id in refuse:
            orig = _Orig()
            orig.sqlstate = code["sqlstate"]
            raise scheduler.DBAPIError("INSERT", {}, orig)
        db.rows.append(params)
        return True

    monkeypatch.setattr(scheduler, "upsert_message", _upsert)
    return SimpleNamespace(refuse=refuse, code=code)


async def test_a_batch_of_500_with_a_nul_mail_takes_one_savepoint(fake_upsert):
    """Test (a): ONE savepoint for the batch, no savepoint for each mail, and
    the NUL mail is written with the NUL removed."""
    db = _FakeDb()
    skips: list[str] = []
    batch = _batch("a")
    kept, _, changed = await scheduler._write_messages(
        db, "acct", batch, _FLOOR, skips=skips)
    assert db.savepoints == 1
    assert changed == _BATCH
    assert skips == []
    assert len(kept) == _BATCH
    assert len(db.rows) == _BATCH
    bad = next(r for r in db.rows if r["provider_id"] == "pm-a-250")
    assert bad["subject"] == "badmail"
    assert bad["body_text"] == "body"
    assert '"Name"' in bad["from_addr"]


async def test_a_refused_batch_falls_back_and_loses_only_the_bad_mail(fake_upsert):
    """Test (b): the database still refuses one mail. The batch savepoint
    rolls back, and the retry writes each mail in its own savepoint."""
    fake_upsert.refuse.add("pm-b-250")
    db = _FakeDb()
    skips: list[str] = []
    _, _, changed = await scheduler._write_messages(
        db, "acct", _batch("b"), _FLOOR, skips=skips)
    assert db.savepoints == 1 + _BATCH
    assert changed == _BATCH - 1
    assert skips == [scheduler.WRITE_REFUSED]
    written = [r["provider_id"] for r in db.rows]
    # Each good mail once: the rows of the first pass rolled back.
    assert len(written) == _BATCH - 1 == len(set(written))
    assert "pm-b-250" not in written


async def test_a_fault_that_is_not_a_row_error_fails_the_batch(fake_upsert):
    """A code or schema defect (here 23505) is no bad mail. It raises, and
    nothing runs again."""
    fake_upsert.refuse.add("pm-c-010")
    fake_upsert.code["sqlstate"] = "23505"
    db = _FakeDb()
    with pytest.raises(scheduler.DBAPIError):
        await scheduler._write_messages(db, "acct", _batch("c"), _FLOOR,
                                        skips=[])
    assert db.savepoints == 1
    assert db.rows == []


async def test_a_session_with_no_savepoint_writes_the_plain_way(fake_upsert):
    class _Plain:
        def __init__(self) -> None:
            self.rows: list[dict[str, Any]] = []

    db = _Plain()
    _, _, changed = await scheduler._write_messages(
        db, "acct", _batch("d")[:3], _FLOOR)
    assert changed == 3
    assert len(db.rows) == 3


# ── 4. the slot timeout, DB-free ────────────────────────────────────────────


async def test_a_slot_timeout_logs_and_has_text(monkeypatch: pytest.MonkeyPatch):
    """Test (c): the wait for a slot ends. The line names the slot count and
    the wait, and ``str(exc)`` is not empty."""
    settings = SimpleNamespace(db_pool_timeout=0.02, db_pool_size=2,
                               db_max_overflow=0, db_background_max=1)
    monkeypatch.setattr(dbmod, "get_settings", lambda: settings)
    dbmod._GATES.clear()
    gate = dbmod._background_gate()
    await gate.acquire()  # another job holds the one slot
    token = dbmod.mark_background()
    try:
        with structlog.testing.capture_logs() as logs, \
                pytest.raises(TimeoutError) as caught:
            async with dbmod._background_slot():
                pytest.fail("no slot was free")
    finally:
        dbmod.release_background(token)
        gate.release()
        dbmod._GATES.clear()
    exc = caught.value
    assert isinstance(exc, dbmod.BackgroundSlotTimeout)
    assert str(exc)
    assert "1 slots" in str(exc)
    assert exc.slots == 1
    assert exc.wait_seconds == pytest.approx(0.06)
    lines = [e for e in logs if e.get("event") == "db.background_slot_timeout"]
    assert len(lines) == 1
    assert lines[0]["slots"] == 1
    assert lines[0]["wait_seconds"] == pytest.approx(0.06)
    assert lines[0]["log_level"] == "warning"


async def test_a_free_slot_still_opens_with_no_line(monkeypatch):
    settings = SimpleNamespace(db_pool_timeout=0.02, db_pool_size=2,
                               db_max_overflow=0, db_background_max=1)
    monkeypatch.setattr(dbmod, "get_settings", lambda: settings)
    dbmod._GATES.clear()
    token = dbmod.mark_background()
    try:
        with structlog.testing.capture_logs() as logs:
            async with dbmod._background_slot():
                await asyncio.sleep(0)
    finally:
        dbmod.release_background(token)
        dbmod._GATES.clear()
    assert not [e for e in logs if e.get("event") == "db.background_slot_timeout"]


# ── R8: the write path on a real database, as a role with no privilege ──────


@contextmanager
def _savepoints():
    """The count of SAVEPOINT statements sent to Postgres in the block."""
    sent: list[str] = []

    def _on(conn, cursor, statement, params, context, executemany):
        if statement.lstrip().upper().startswith("SAVEPOINT"):
            sent.append(statement)

    event.listen(Engine, "before_cursor_execute", _on)
    try:
        yield sent
    finally:
        event.remove(Engine, "before_cursor_execute", _on)


def _stored(admin, account_id: str) -> dict[str, Any]:
    with admin.connect() as c:
        rows = c.execute(text(
            "SELECT provider_message_id, subject, body_text, from_address "
            "FROM email_messages WHERE account_id = CAST(:a AS uuid)"),
            {"a": account_id}).fetchall()
    return {r.provider_message_id: r for r in rows}


def _wipe(admin, account_id: str) -> None:
    with admin.begin() as c:
        c.execute(text("DELETE FROM email_messages WHERE account_id = "
                       "CAST(:a AS uuid)"), {"a": account_id})
    _purge(admin, [account_id])


async def _write(p, org: str, account_id: str, batch: list[_Msg],
                 skips: list[str]) -> int:
    dsn = p.app_url.render_as_string(hide_password=False)
    token = clear_tenant()
    try:
        async with tenant_engine_scope(dsn), tenant_session(org) as db:
            _, _, changed = await scheduler._write_messages(
                db, account_id, batch, _FLOOR, skips=skips)
    finally:
        release_tenant(token)
    return changed


@_DB_GATE
class TestTheBatchOnARealDatabase:
    async def test_500_mails_with_a_nul_mail_write_in_one_savepoint(
        self, promoted, app_engine,  # noqa: F811
    ):
        """Test (a) and (d): one SAVEPOINT for 500 mails, every row stored,
        the NUL and the lone surrogate removed, as ``acb_app_h3rls``."""
        _assert_non_priv(app_engine)
        p = promoted
        aid = _seed_account(p.admin_engine, org=p.org_b,
                            owner=f"t5528-{uuid.uuid4().hex[:6]}@t5528.test")
        tag = uuid.uuid4().hex[:8]
        batch = _batch(tag)
        batch[10] = replace(batch[10], subject="lone" + _LONE)
        skips: list[str] = []
        try:
            with _savepoints() as sent:
                changed = await _write(p, p.org_b, aid, batch, skips)
            assert len(sent) == 1, sent[:3]
            assert changed == _BATCH
            assert skips == []
            rows = _stored(p.admin_engine, aid)
            assert len(rows) == _BATCH
            bad = rows[f"pm-{tag}-250"]
            assert bad.subject == "badmail"
            assert bad.body_text == "body"
            assert bad.from_address["name"] == "Name"
            assert rows[f"pm-{tag}-010"].subject == "lone"
        finally:
            _wipe(p.admin_engine, aid)

    async def test_a_refused_mail_falls_back_and_only_it_is_lost(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """Test (b) and (d): with the strip off, Postgres refuses the NUL. The
        batch savepoint rolls back, and the retry keeps the 499 good mails."""
        _assert_non_priv(app_engine)
        p = promoted
        aid = _seed_account(p.admin_engine, org=p.org_b,
                            owner=f"t5528-{uuid.uuid4().hex[:6]}@t5528.test")
        tag = uuid.uuid4().hex[:8]
        monkeypatch.setattr(persist, "strip_nul", lambda v: v)
        skips: list[str] = []
        try:
            with _savepoints() as sent:
                changed = await _write(p, p.org_b, aid, _batch(tag), skips)
            assert len(sent) == 1 + _BATCH
            assert changed == _BATCH - 1
            assert skips == [scheduler.WRITE_REFUSED]
            rows = _stored(p.admin_engine, aid)
            assert len(rows) == _BATCH - 1
            assert f"pm-{tag}-250" not in rows
            assert rows[f"pm-{tag}-249"].subject == "mail 249"
            assert rows[f"pm-{tag}-251"].subject == "mail 251"
        finally:
            _wipe(p.admin_engine, aid)
