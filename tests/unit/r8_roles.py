"""One portable ALTER ROLE for the R8 fixtures (AROH-1g, task 4822).

PG16 refuses any non-superuser that NAMES SUPERUSER, NOSUPERUSER, BYPASSRLS,
NOBYPASSRLS, REPLICATION or NOREPLICATION in ``ALTER ROLE``, even on a role it
made. Cloud SQL's ``postgres`` is not a superuser. A new role already has the
NO* defaults, so ``alter_role`` leaves those words out when the session is not
a superuser, then reads ``pg_roles`` to prove the role is still bound by RLS.
On a superuser session the statement runs exactly as written.
"""
from __future__ import annotations

import re

from sqlalchemy import text

_PRIVILEGED = re.compile(
    r"\s+(?:NO)?(?:SUPERUSER|BYPASSRLS|REPLICATION)\b", re.IGNORECASE)
_ROLE = re.compile(r"ALTER\s+ROLE\s+(\S+)", re.IGNORECASE)


def session_is_superuser(conn) -> bool:
    return bool(conn.execute(text(
        "SELECT rolsuper FROM pg_roles WHERE rolname = current_user")).scalar())


def alter_role(conn, sql: str) -> None:
    """Run an ``ALTER ROLE`` statement the way the session role may run it."""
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
