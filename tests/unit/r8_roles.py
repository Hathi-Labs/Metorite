"""One portable ALTER ROLE for the R8 fixtures (AROH-1g, task 4822).

PG16 refuses any non-superuser that NAMES SUPERUSER, NOSUPERUSER, BYPASSRLS,
NOBYPASSRLS, REPLICATION or NOREPLICATION in ``ALTER ROLE``, even on a role it
made. Cloud SQL's ``postgres`` is not a superuser. A new role already has the
NO* defaults, so ``alter_role`` leaves those words out when the session is not
a superuser, then reads ``pg_roles`` to prove the role is still bound by RLS.
On a superuser session the statement runs exactly as written.

Advisory (R7), AROH-1i 2c-g (task 5228): an R8 test that needs an act only a
superuser has (SET ROLE to a role the login is not a member of, a SUSET
parameter such as ``deadlock_timeout``, ending a superuser backend) takes the
membership through :func:`member_of`, or skips by name when
:func:`session_is_superuser` (or ``has_parameter_privilege`` for a
parameter) is false. CI logs in as a superuser, so no CI test
can fail on a new such act. The check is the census run on aroh-sql-test.
"""
from __future__ import annotations

import random
import re
import time
from contextlib import contextmanager

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

_PRIVILEGED = re.compile(
    r"\s+(?:NO)?(?:SUPERUSER|BYPASSRLS|REPLICATION)\b", re.IGNORECASE)
_ROLE = re.compile(r"ALTER\s+ROLE\s+(\S+)", re.IGNORECASE)


def session_is_superuser(conn) -> bool:
    return bool(conn.execute(text(
        "SELECT rolsuper FROM pg_roles WHERE rolname = current_user")).scalar())


#: Task 5269. A role is a row of the shared catalog of the CLUSTER. The
#: xdist workers alter the same role (``acb_app_h3rls``) from their own
#: databases at once, and the loser fails with "tuple concurrently updated".
#: An advisory lock cannot order them: it belongs to one database. Postgres
#: does not wait on a catalog row that another open transaction updated: it
#: fails at once. So :func:`alter_role` tries the ALTER again after a short,
#: growing wait with jitter, up to about 7 seconds in all.
_ALTER_TRIES = 30
_CONCURRENT = "tuple concurrently updated"


def _concurrent_update(exc: BaseException) -> bool:
    return _CONCURRENT in str(getattr(exc, "orig", exc))


def alter_role(conn, sql: str) -> None:
    """Run an ``ALTER ROLE`` statement the way the session role may run it.

    Task 5269: a concurrent update of the same role by another session is
    tried again, up to ``_ALTER_TRIES`` times. Inside a transaction each try
    runs in a savepoint, so a lost try does not abort the caller's
    transaction. An AUTOCOMMIT connection has no transaction to save. Any
    other error goes up at once. Fence: ``test_r8_roles_concurrent_r8.py``."""
    autocommit = getattr(conn.connection.driver_connection, "autocommit", False)
    for attempt in range(_ALTER_TRIES):
        try:
            if autocommit:
                _alter_role(conn, sql)
            else:
                with conn.begin_nested():
                    _alter_role(conn, sql)
            return
        except DBAPIError as exc:
            if not _concurrent_update(exc) or attempt == _ALTER_TRIES - 1:
                raise
            time.sleep(min(0.25, 0.02 * (attempt + 1)) + random.random() * 0.05)


def _alter_role(conn, sql: str) -> None:
    if session_is_superuser(conn):
        conn.execute(text(sql))
        return
    conn.execute(text(_PRIVILEGED.sub("", sql)))
    role = _ROLE.match(sql.strip()).group(1).strip('"')
    wants_bound = re.search(r"\bNO(?:SUPERUSER|BYPASSRLS)\b", sql, re.IGNORECASE)
    if wants_bound:
        row = conn.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = :r"),
            {"r": role}).one()
        assert (row.rolsuper, row.rolbypassrls) == (False, False), (
            f"role {role} is not bound by RLS: {tuple(row)}")


@contextmanager
def member_of(engine, role: str):
    """Make the login of ``engine`` a member of ``role`` for the block, so
    that it may run ``ALTER ... OWNER TO role`` and move the object back
    (AROH-1i 2c-c, task 5206).

    A superuser needs nothing, so on CI nothing is granted. Cloud SQL's
    ``postgres`` is not a superuser: PG16 lets it give an object to ``role``
    only when it may SET ROLE to ``role``, and lets it alter an object that
    ``role`` owns only when it holds the privileges of ``role``. A role that
    the login made may still have no ``pg_auth_members`` row on Cloud SQL, so
    the GRANT is tried, not predicted. The membership is revoked after the
    block, also when the block fails. A membership that the login already
    holds, with any options, is left exactly as it was: no GRANT and no
    REVOKE. A REVOKE would drop the whole row, and on aroh-sql-test it once
    dropped ``acb_definer <- postgres`` (INHERIT FALSE, SET TRUE) that
    migration 550 made.
    """
    with engine.connect() as c:
        if session_is_superuser(c) or c.execute(text(
                "SELECT current_user = :r"), {"r": role}).scalar():
            yield
            return
    with engine.begin() as c:
        held = c.execute(text(
            "SELECT 1 FROM pg_auth_members a JOIN pg_roles r ON r.oid = a.roleid "
            "JOIN pg_roles m ON m.oid = a.member "
            "WHERE r.rolname = :r AND m.rolname = current_user"),
            {"r": role}).first()
        if held is None:
            c.execute(text(f'GRANT "{role}" TO CURRENT_USER WITH INHERIT TRUE, SET TRUE'))
    if held is not None:
        # A membership the login already had stays as it was.
        yield
        return
    try:
        yield
    finally:
        with engine.begin() as c:
            c.execute(text(f'REVOKE "{role}" FROM CURRENT_USER'))
