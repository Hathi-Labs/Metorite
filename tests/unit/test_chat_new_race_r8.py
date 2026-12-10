"""Task 5635 (Rung 0): a new chat's first run must not read as another tenant's.

The production bug. The browser sends ``POST /chat/sessions`` and does not
wait (``lib/sessions.ts`` ``_syncSessionToDb``). So the first
``POST /agent/run/stream`` races the create. The create holds the advisory
lock ``'chat_new:' || id`` and inserts the row at the end of its
transaction. Under READ COMMITTED, ``rooms._load_room`` read no row, the
create committed, and then ``chat_session_exists`` saw the row in a new
snapshot. The room resolve answered ``_ELSEWHERE``, so the member got 403 on
the member's OWN new chat (log ``rooms.session_of_another_tenant``).

This suite runs the real ``_load_room`` and ``resolve_room_access`` against
the H3 rehearsal catalog, as its NOSUPERUSER NOBYPASSRLS role, with FORCE RLS.

Mutations this suite catches (R7):

* ``_load_room`` without the lock and the second bound read: the two race
  cases go red (``_ELSEWHERE``, or the unsaved thread).
* a lock wait that grants owner on time-out: the lock case goes red.
* ``_elsewhere()`` made permissive or chatty: the org B case goes red.
* NULL from ``chat_session_exists`` read as "elsewhere" again: the NULL case
  answers 403, not 503.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_chat_new_race_r8.py -v -rs
"""
from __future__ import annotations

import threading
import time
import uuid

import pytest

pytest.importorskip("sqlalchemy")

import acb_graph.db as graph_db
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

# Resolved by name as fixtures, so ruff sees them as unused (F401) and the
# test signatures as redefinitions (F811). The imports are load-bearing.
from tests.unit.test_chat_write_under_rls import (  # noqa: F401
    _ALICE,
    _CAROL,
    _org_b_session,
    members,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended('chat_new:' || :id, 0))"


@pytest.fixture
def loader(members, app_engine, monkeypatch):  # noqa: F811
    """``acb_graph`` sessions open as the app role. Yields the engine too,
    so a test can watch the statements that ``_load_room`` sends."""
    eng = create_engine(members.app_url, poolclass=NullPool, future=True)
    factory = sessionmaker(bind=eng, expire_on_commit=False, future=True)
    monkeypatch.setattr(graph_db, "_session_factory", lambda: factory)
    try:
        yield members, eng
    finally:
        eng.dispose()


class _Creator:
    """``POST /chat/sessions`` in flight: the lock, then the row, no commit.

    It uses its own engine as the app role, bound to the member's org, as
    ``chat._open_new_session_locked`` does.
    """

    def __init__(self, promoted, org: str, sid: str, *, insert: bool = True):  # noqa: F811
        self.engine = create_engine(promoted.app_url, poolclass=NullPool, future=True)
        self.conn = self.engine.connect()
        self.tx = self.conn.begin()
        self.conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": org})
        self.conn.execute(text(_LOCK_SQL), {"id": sid})
        if insert:
            self.conn.execute(text(
                "INSERT INTO chat_session (id, user_id, agent_name) "
                "VALUES (:id, :u, 'orchestrator')"), {"id": sid, "u": _ALICE})

    def commit(self) -> None:
        if self.tx.is_active:
            self.tx.commit()

    def close(self) -> None:
        if self.tx.is_active:
            self.tx.rollback()
        self.conn.close()
        self.engine.dispose()


def _sid() -> str:
    return f"r5635-{uuid.uuid4().hex[:12]}"


def _assert_own_room(access) -> None:
    assert access.resolve_failed is False
    assert access.unknown_session is False, "the row of the create was not read"
    assert (access.role, access.can_read, access.can_send) == ("owner", True, True)


# ── The reproducer: the create commits between the two reads ────────────────

def test_a_create_that_commits_after_the_bound_read_is_the_members_own(loader):
    """🔴 The production bug, made exact. The create commits right after the
    first bound read of ``_load_room``. The old code then asked the existence
    check, which saw the committed row, and answered ``_ELSEWHERE`` (403)."""
    from gateway import rooms

    db, eng = loader
    sid = _sid()
    creator = _Creator(db, db.org_a, sid)
    seen: list[str] = []

    def _after(_conn, _cursor, statement, _params, _context, _many):
        seen.append(statement)
        if "FROM chat_session WHERE id" in statement and len(seen) <= 3:
            creator.commit()

    event.listen(eng, "after_cursor_execute", _after)
    try:
        loaded = rooms._load_room(sid, _ALICE, db.org_a)
        assert loaded is not rooms._ELSEWHERE, "the member's own new chat read as another tenant's"
        assert isinstance(loaded, dict)
        assert loaded["session"].user_id == _ALICE
    finally:
        event.remove(eng, "after_cursor_execute", _after)
        creator.close()
    access = rooms.resolve_room_access(sid, _ALICE, organization_id=db.org_a)
    _assert_own_room(access)


def test_the_resolve_waits_for_a_create_in_flight(loader):
    """The run resolves the room while the create holds the lock. The resolve
    waits on the lock, the create commits, and the run reads the row."""
    from gateway import rooms

    db, _eng = loader
    sid = _sid()
    creator = _Creator(db, db.org_a, sid)
    out: dict = {}

    def _resolve():
        out["access"] = rooms.resolve_room_access(sid, _ALICE, organization_id=db.org_a)

    worker = threading.Thread(target=_resolve, daemon=True)
    try:
        worker.start()
        waited = False
        deadline = time.monotonic() + 8
        with db.admin_engine.connect() as c:
            while time.monotonic() < deadline and not waited:
                waited = bool(c.execute(text(
                    "SELECT count(*) FROM pg_locks "
                    "WHERE locktype = 'advisory' AND NOT granted "
                    # This database only: under xdist each worker has its own.
                    "AND database = (SELECT oid FROM pg_database "
                    "WHERE datname = current_database())")).scalar())
                if not waited:
                    time.sleep(0.05)
        creator.commit()
        worker.join(timeout=15)
    finally:
        creator.close()
    assert not worker.is_alive()
    assert waited, "the resolve did not wait on the lock of the create"
    _assert_own_room(out["access"])


def test_a_lock_wait_that_runs_out_answers_503(loader, monkeypatch):
    from gateway import rooms

    db, _eng = loader
    monkeypatch.setattr(rooms, "_NEW_CHAT_LOCK_TIMEOUT", "200ms")
    sid = _sid()
    creator = _Creator(db, db.org_a, sid, insert=False)
    try:
        access = rooms.resolve_room_access(sid, _ALICE, organization_id=db.org_a)
    finally:
        creator.close()
    assert (access.role, access.can_read, access.can_send) == (None, False, False)
    assert access.resolve_failed is True
    assert access.refusal_status == 503
    assert access.refusal_headers == {"Retry-After": "2", "X-Refusal": "room_check"}


# ── What must not change ────────────────────────────────────────────────────

def test_a_true_row_of_another_org_still_answers_a_neutral_403(loader):
    from gateway import rooms

    db, _eng = loader
    sid = _org_b_session(db)
    assert rooms._load_room(sid, _ALICE, db.org_a) is rooms._ELSEWHERE
    access = rooms.resolve_room_access(sid, _ALICE, organization_id=db.org_a)
    assert (access.role, access.can_read, access.can_send) == (None, False, False)
    assert access.resolve_failed is False
    assert access.refusal_status == 403
    assert access.refusal_headers is None
    said = access.denied("send messages") + repr(access)
    for leak in (db.org_b, _CAROL, "s15-b.test"):
        assert leak not in said


def test_a_truly_new_id_is_still_the_members_own_thread(loader):
    from gateway import rooms

    db, _eng = loader
    access = rooms.resolve_room_access(_sid(), _ALICE, organization_id=db.org_a)
    assert (access.role, access.can_send, access.unknown_session) == ("owner", True, True)
    assert access.resolve_failed is False


def test_null_from_the_existence_check_answers_503(loader, monkeypatch):
    """A NULL means "cannot tell". It is an outage, not a refusal."""
    from gateway import rooms

    db, _eng = loader
    monkeypatch.setattr(rooms, "session_exists_anywhere", lambda *_a: None)
    access = rooms.resolve_room_access(_sid(), _ALICE, organization_id=db.org_a)
    assert (access.role, access.can_send) == (None, False)
    assert access.resolve_failed is True
    assert access.refusal_status == 503
    assert access.refusal_headers == {"Retry-After": "2", "X-Refusal": "room_check"}
