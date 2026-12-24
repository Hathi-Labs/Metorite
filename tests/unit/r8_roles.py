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


def member_in_tx(conn, role: str) -> None:
    """The twin of :func:`member_of` for a ``role`` that a test makes inside
    its own open transaction (task 5379). The login of ``conn`` becomes a
    member of ``role`` WITH INHERIT TRUE, SET TRUE, so it may give a table to
    ``role``, alter it after that, and SET ROLE to it. The GRANT is part of
    the transaction, so the rollback of the test takes it away. A superuser
    needs nothing, so on CI nothing is granted.

    The membership gives the privileges of the owner, not the ownership. A
    table that ``role`` owns with FORCE ROW LEVEL SECURITY still binds the
    login: read it one organization at a time with :func:`rows_in_org`."""
    if session_is_superuser(conn):
        return
    conn.execute(text(f'GRANT "{role}" TO CURRENT_USER WITH INHERIT TRUE, SET TRUE'))


def rows_in_org(conn, org: str, sql: str) -> list:
    """The rows of ``sql`` with ``app.tenant_id`` bound to ``org``, in a
    savepoint that rolls back (task 5379). ``sql`` filters on ``:org``
    itself, so a superuser, whom RLS does not bind, gets the same rows.

    The rollback puts back the value of the setting, but a setting that was
    never set reads ``''`` after it, not NULL, and ``''::uuid`` fails. So
    call this only after the step that must run with no tenant."""
    with conn.begin_nested() as sp:
        conn.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        rows = conn.execute(text(sql), {"org": org}).all()
        sp.rollback()
    return rows


# ── A replay of migration text, as the owner of each function it replaces ────
#
# AROH-1i 2c-e (task 5226). Migration 550 gives the cross-tenant lookups to
# ``acb_definer``. Cloud SQL's ``postgres`` holds that role WITH INHERIT FALSE,
# SET TRUE, so it is not the owner of the lookups. An old file that a test runs
# again does ``CREATE OR REPLACE FUNCTION`` and ``COMMENT ON FUNCTION`` on them,
# and PG16 refuses: "must be owner of function". A superuser never sees this.
#
# ``replay_as_owners`` runs only those statements under ``SET ROLE <owner>``.
# The rest of the file (tables, policies, grants) still runs as the login, which
# owns them. The membership options of the login do not change.

#: The statements on a function that need its owner.
_OWNED_STATEMENT = re.compile(
    r"(?P<kind>CREATE\s+OR\s+REPLACE\s+FUNCTION|COMMENT\s+ON\s+FUNCTION|ALTER\s+FUNCTION"
    # GRANT and REVOKE too (task 5247): run as the login, which holds X* from
    # the owner, a GRANT adds a second grantor and the ACL no longer matches.
    r"|(?:GRANT|REVOKE)\s+(?:GRANT\s+OPTION\s+FOR\s+)?[\w\s,]+?\s+ON\s+FUNCTION)"
    r"\s+(?:\"?(?P<schema>\w+)\"?\s*\.\s*)?\"?(?P<name>\w+)\"?\s*\(",
    re.IGNORECASE)
_SET_ROLE = re.compile(r"SET\s+(?P<local>LOCAL\s+)?(?:SESSION\s+)?ROLE\s+(?!NONE\b)",
                       re.IGNORECASE)
_RESET_ROLE = re.compile(r"(?:RESET\s+ROLE|SET\s+(?:LOCAL\s+|SESSION\s+)?ROLE\s+NONE)\b",
                         re.IGNORECASE)
_TX_END = re.compile(r"(?:COMMIT|ROLLBACK|END|ABORT)\b", re.IGNORECASE)
_DOLLAR = re.compile(r"\$(?:[A-Za-z_][A-Za-z_0-9]*)?\$")


def split_statements(sql: str) -> list[tuple[int, int]]:
    """The ``(start, end)`` span of each top-level statement of *sql*. A span
    ends after its ``;``. Comments, quoted text and dollar-quoted bodies do not
    split a statement."""
    spans: list[tuple[int, int]] = []
    i, start, n = 0, 0, len(sql)
    while i < n:
        if sql.startswith("--", i):
            j = sql.find("\n", i)
            i = n if j < 0 else j + 1
        elif sql.startswith("/*", i):
            depth, i = 1, i + 2
            while i < n and depth:
                if sql.startswith("/*", i):
                    depth, i = depth + 1, i + 2
                elif sql.startswith("*/", i):
                    depth, i = depth - 1, i + 2
                else:
                    i += 1
        elif sql[i] in "'\"":
            quote = sql[i]
            backslash = quote == "'" and i > 0 and sql[i - 1] in "eE" and (
                i < 2 or not (sql[i - 2].isalnum() or sql[i - 2] == "_"))
            i += 1
            while i < n:
                if (backslash and sql[i] == "\\") or sql.startswith(quote * 2, i):
                    i += 2  # an escaped character, or a doubled quote
                elif sql[i] == quote:
                    i += 1
                    break
                else:
                    i += 1
        elif sql[i] == "$" and (m := _DOLLAR.match(sql, i)) and not (
                i > 0 and (sql[i - 1].isalnum() or sql[i - 1] == "_")):
            j = sql.find(m.group(0), m.end())
            i = n if j < 0 else j + len(m.group(0))
        elif sql[i] == ";":
            spans.append((start, i + 1))
            i += 1
            start = i
        else:
            i += 1
    if sql[start:].strip():
        spans.append((start, n))
    return spans


def _head(sql: str, start: int, end: int) -> int:
    """The index of the first word of the statement in ``sql[start:end]``,
    after white space and comments."""
    i = start
    while i < end:
        if sql[i].isspace():
            i += 1
        elif sql.startswith("--", i):
            j = sql.find("\n", i, end)
            i = end if j < 0 else j + 1
        elif sql.startswith("/*", i):
            j = sql.find("*/", i + 2, end)
            i = end if j < 0 else j + 2
        else:
            break
    return i


def _owners(conn, names: set[str]) -> dict[tuple[str, str], tuple[str, bool]]:
    """For each ``(schema, function name)`` in *names* that the login may not
    change as itself, but may SET ROLE to its owner: the owner, and whether
    that owner may CREATE in the schema. A function that the login owns, or
    whose owner it inherits, is left out, so a superuser gets an empty map."""
    if not names:
        return {}
    rows = conn.execute(text(
        "SELECT n.nspname, p.proname, r.rolname, "
        "       has_schema_privilege(p.proowner, p.pronamespace, 'CREATE') AS can_create, "
        "       pg_has_role(current_user, p.proowner, 'SET') AS can_set "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "JOIN pg_roles r ON r.oid = p.proowner "
        "WHERE p.proname = ANY(:names) "
        "  AND NOT pg_has_role(current_user, p.proowner, 'USAGE')"),
        {"names": sorted(names)}).all()
    found: dict[tuple[str, str], tuple[str, bool]] = {}
    for schema, name, owner, can_create, can_set in rows:
        if not can_set:
            continue  # the statement fails as it would without this helper
        prior = found.setdefault((schema, name), (owner, bool(can_create)))
        assert prior[0] == owner, (
            f"{schema}.{name} has overloads with two owners: {prior[0]} and {owner}")
    return found


def as_owners(conn, sql: str) -> str:
    """*sql* with each ``CREATE OR REPLACE FUNCTION``, ``COMMENT ON FUNCTION``
    and ``ALTER FUNCTION`` on a function that the login of *conn* does not
    own put between ``SET ROLE <owner>`` and ``RESET ROLE``. When the owner
    may not CREATE in the schema, a ``GRANT CREATE`` comes before and a
    ``REVOKE CREATE`` after, as migration 550 does. A statement that the text
    already runs under its own ``SET ROLE`` is not changed. On a superuser
    session, or when the login owns each function, the text is returned
    unchanged."""
    spans = split_statements(sql)
    targets: dict[int, tuple[str, str, bool]] = {}
    for start, end in spans:
        h = _head(sql, start, end)
        m = _OWNED_STATEMENT.match(sql, h, end)
        if m:
            targets[h] = ((m.group("schema") or "public").lower(), m.group("name").lower(),
                          m.group("kind").upper().startswith("CREATE"))
    owners = _owners(conn, {name for _, name, _ in targets.values()})
    if not owners:
        return sql
    out: list[str] = []
    cursor, role, local = 0, False, False
    for start, end in spans:
        h = _head(sql, start, end)
        if m := _SET_ROLE.match(sql, h, end):
            role, local = True, bool(m.group("local"))
        elif _RESET_ROLE.match(sql, h, end) or (local and _TX_END.match(sql, h, end)):
            role = local = False
        target = targets.get(h)
        hit = owners.get(target[:2]) if target else None
        if role or hit is None:
            continue
        schema, (owner, can_create) = target[0], hit
        grant = target[2] and not can_create
        before = (f'GRANT CREATE ON SCHEMA "{schema}" TO "{owner}";\n' if grant else ""
                  ) + f'SET ROLE "{owner}";\n'
        after = ("" if sql[start:end].rstrip().endswith(";") else ";") + "\nRESET ROLE;" + (
            f'\nREVOKE CREATE ON SCHEMA "{schema}" FROM "{owner}";' if grant else "")
        out += [sql[cursor:h], before, sql[h:end], after]
        cursor = end
    out.append(sql[cursor:])
    return "".join(out)


_LOGIN_GRANTS = """
SELECT p.oid::regprocedure::text,
       CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE quote_ident(g.rolname) END,
       a.privilege_type, a.is_grantable, quote_ident(o.rolname)
  FROM pg_proc p
 CROSS JOIN LATERAL aclexplode(p.proacl) a
  LEFT JOIN pg_roles g ON g.oid = a.grantee
  JOIN pg_roles o ON o.oid = p.proowner
 WHERE a.grantor = (SELECT oid FROM pg_roles WHERE rolname = current_user)
   AND p.proowner <> a.grantor
   AND NOT pg_has_role(current_user, p.proowner, 'USAGE')
"""


def _login_grants(cur) -> set[tuple[str, str, str, bool, str]]:
    """The grants on functions of an owner that the login does not inherit,
    where the login is the grantor:
    ``(regprocedure, grantee, privilege, grantable, owner)``."""
    cur.execute(_LOGIN_GRANTS)
    return {tuple(row) for row in cur.fetchall()}


def replay_as_owners(conn, sql: str) -> None:
    """Run migration text *sql* on the DBAPI cursor of the SQLAlchemy
    connection *conn*, through :func:`as_owners`. It runs inside the open
    transaction of *conn*, with no parameters (so a ``%`` needs no escape).

    If the text fails, PG rolls back the ``SET ROLE`` and the ``GRANT CREATE``
    with the transaction. The helper still rolls back and sends ``RESET ROLE``
    before it raises again, so the pooled connection never keeps the owner."""
    body = as_owners(conn, sql)
    raw = conn.connection.dbapi_connection
    try:
        with raw.cursor() as cur:
            before = _login_grants(cur)
            cur.execute(body)
            # A GRANT that the text builds at run time (EXECUTE format(...) in
            # a DO block) is no top-level statement, so it ran as the login
            # and made the login a second grantor (task 5247, migration 236).
            # A fresh ladder runs that GRANT as the owner, so the owner makes
            # each such new grant again, and the login takes its copy back.
            for proc, grantee, privilege, grantable, owner in sorted(
                    _login_grants(cur) - before):
                option = " WITH GRANT OPTION" if grantable else ""
                cur.execute(f"SET ROLE {owner}")
                cur.execute(f"GRANT {privilege} ON FUNCTION {proc} TO {grantee}{option}")
                cur.execute("RESET ROLE")
                cur.execute(f"REVOKE {privilege} ON FUNCTION {proc} FROM {grantee}")
    except Exception:
        raw.rollback()
        with raw.cursor() as cur:
            cur.execute("RESET ROLE")
        raw.commit()
        raise
