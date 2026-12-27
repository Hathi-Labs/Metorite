"""A table lock that another session holds, for a test of a statement timeout.

A short ``statement_timeout`` on a slow scan is a race. A fast machine can end
the scan in time. A limit as short as the prepare of a statement can also end
between Parse and Bind, and asyncpg then closes the connection. A lock is no
race. Postgres takes the lock of a table in Parse, so a statement that reads
the table waits there until its own limit cancels it.

The lock has a bound. When a change removes the limit of the statement,
Postgres ends the session of the lock after :data:`BOUND_S`. The statement
then runs, and the test goes red in place of a hang. The bound counts from the
lock, so it also covers the work of the client before the statement. The first
call of a tool in a process took 13 s on a loaded machine.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator

from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

#: A limit for a statement that must time out. The other statements of the call
#: end well inside it, so the locked statement is the one that stops.
LIMIT_MS = 250
#: The longest time that the lock holds, in seconds.
BOUND_S = 30


@contextlib.contextmanager
def held_lock(engine: Engine, table: str) -> Iterator[None]:
    """Hold ``ACCESS EXCLUSIVE`` on *table* in one more session of *engine*."""
    with engine.connect() as holder:
        holder.exec_driver_sql(f"SET LOCAL lock_timeout = '{BOUND_S}s'")
        holder.exec_driver_sql(f"SET LOCAL idle_in_transaction_session_timeout = '{BOUND_S}s'")
        holder.exec_driver_sql(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE")
        try:
            yield
        finally:
            # An error here means that the bound ended the session, and the lock too.
            with contextlib.suppress(DBAPIError):
                holder.rollback()
