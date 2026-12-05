"""Task 5269: ``alter_role`` is safe when xdist workers alter one role at once.

The R8 fixtures of many files alter the same shared role (for example
``acb_app_h3rls`` in ``test_h3_rls_promotion_rehearsal.py``). A role is a row
of the shared catalog, so two sessions that alter it at the same moment can
fail with "tuple concurrently updated". On ``-n 2``,
``test_studio_action_door_r8.py`` failed at fixture setup that way. Each
worker alters the role from its own database, so an advisory lock (which
belongs to one database) cannot order them. ``r8_roles.alter_role`` tries the
ALTER again on that error, in a savepoint inside a transaction.

The fence (R7) is this file. Eight threads alter one scratch role many times
at once, half on AUTOCOMMIT connections and half inside transactions. Every
ALTER must succeed, and a transaction that held a lost try must still commit.

Mutation O-M5269a: set ``r8_roles._ALTER_TRIES = 1``. The race then shows as
"tuple concurrently updated".

It needs a real Postgres: R8, set ``TENANT_LADDER_DATABASE_URL``.
"""
from __future__ import annotations

import os
import threading
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import r8_roles
from tests.unit.r8_roles import alter_role

_URL = os.environ.get("TENANT_LADDER_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason="TENANT_LADDER_DATABASE_URL unset. R8 needs a real Postgres, and a skip is not a pass.",
)

_THREADS = 8
_ROUNDS = 25


@pytest.fixture
def scratch_role():
    role = f"r8_roles_race_{uuid.uuid4().hex[:8]}"
    admin = create_engine(make_url(_URL), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f"CREATE ROLE {role} LOGIN"))
    try:
        yield admin, role
    finally:
        with admin.connect() as c:
            c.execute(text(f"DROP ROLE IF EXISTS {role}"))
        admin.dispose()


def test_concurrent_alters_of_one_role_all_succeed(scratch_role):
    admin, role = scratch_role
    tx = create_engine(make_url(_URL), pool_size=_THREADS, max_overflow=0)
    errors: list[BaseException] = []
    start = threading.Barrier(_THREADS)

    def worker(n: int) -> None:
        try:
            start.wait(timeout=30)
            for i in range(_ROUNDS):
                sql = (f"ALTER ROLE {role} WITH LOGIN NOSUPERUSER NOBYPASSRLS"
                       f" PASSWORD 'pw{n}x{i}'")
                if n % 2:
                    with admin.connect() as c:
                        alter_role(c, sql)
                else:
                    with tx.begin() as c:
                        alter_role(c, sql)
        except BaseException as exc:  # noqa: BLE001 - the test reports every failure
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(_THREADS)]
    try:
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=120)
        assert not any(t.is_alive() for t in threads), "a worker hung"
        assert errors == [], [f"{type(e).__name__}: {e}" for e in errors[:3]]
    finally:
        tx.dispose()


def test_another_error_is_not_tried_again(scratch_role, monkeypatch):
    """Only the concurrent update is tried again. A missing role fails at
    once, with one try."""
    admin, _ = scratch_role
    tries: list[str] = []
    real = r8_roles._alter_role

    def counted(conn, sql):
        tries.append(sql)
        return real(conn, sql)

    monkeypatch.setattr(r8_roles, "_alter_role", counted)
    with admin.connect() as c, pytest.raises(Exception, match="does not exist"):
        alter_role(c, "ALTER ROLE r8_roles_no_such_role_5269 WITH LOGIN")
    assert len(tries) == 1


def test_a_lost_try_in_a_transaction_keeps_the_transaction(scratch_role):
    """Inside a transaction, a try runs in a savepoint. After it, the
    caller's transaction still works and commits."""
    admin, role = scratch_role
    tx = create_engine(make_url(_URL))
    try:
        with tx.begin() as c:
            alter_role(c, f"ALTER ROLE {role} WITH LOGIN NOSUPERUSER NOBYPASSRLS")
            assert c.execute(text("SELECT 1")).scalar() == 1
    finally:
        tx.dispose()
