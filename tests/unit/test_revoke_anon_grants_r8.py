"""R8 — the SEC-ANON migration on a real Postgres (task 4935).

The migration takes every table, sequence and function grant in ``public``
from the Supabase roles ``anon`` and ``authenticated``, and their default
privileges. It is found by CONTENT (the ``SEC-ANON`` marker), never by number
(R1).

* **A1** after the file, neither role holds a grant on any relation in ``public``.
* **A2** the same for a function (read from ``proacl``, since PUBLIC keeps
  EXECUTE by default and ``has_function_privilege`` would say yes).
* **A3** the default privileges of the role that runs the file hold no entry
  for either role, so a table made later gets none.
* **A4** a grant to any other role stays.
* **A5** the file runs twice with no error.
* **A6** a role that does not exist is skipped, no error.
* **A7** a grant of another grantor survives the REVOKE, so the file FAILS, names
  it and rolls back (the runner is not a superuser).

R7, the mutations. Each one turns a test here red:

* S1 drop the ``ALL TABLES`` revoke -> ``test_a1_neither_role_holds_a_grant_after_the_file``.
* S2 drop the ``ALL SEQUENCES`` revoke -> ``test_a1_neither_role_holds_a_grant_after_the_file``.
* S3 drop the ``ALL FUNCTIONS`` revoke -> ``test_a2_neither_role_may_run_a_function``.
* S4 drop the ``ALTER DEFAULT PRIVILEGES`` block -> ``test_a3_a_new_table_gets_no_grant``.
* S5 make the revoke hit every role -> ``test_a4_a_grant_to_another_role_stays``.
* S6 drop the ``authenticated`` name from the loop ->
  ``test_a1_neither_role_holds_a_grant_after_the_file``.
* S7 drop the ``ON SEQUENCES`` or the ``ON FUNCTIONS`` default-privilege line ->
  ``test_a3_a_new_table_gets_no_grant``.
* S8 drop the last block (the survivor check) ->
  ``test_a7_a_grant_of_another_grantor_fails_the_file``.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_revoke_anon_grants_r8.py -v -rs
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.r8_roles import session_is_superuser

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

ROOT = Path(__file__).resolve().parents[2]
MARKER = "SEC-ANON (task 4935)"
ROLES = ("anon", "authenticated")
KEEP = "sec_anon_keep"
TABLE = "sec_anon_probe"
SEQ = "sec_anon_probe_seq"
FN = "sec_anon_probe_fn"


def migration() -> Path:
    found = [p for p in (ROOT / "infra" / "postgres").glob("*.sql")
             if MARKER in p.read_text(encoding="utf-8")]
    assert len(found) == 1, f"one file holds the SEC-ANON marker, found {found}"
    return found[0]


def _run(p, sql: str, **params):
    with p.admin_engine.begin() as c:
        return c.execute(text(sql), params).all() if sql.lstrip().upper().startswith(
            "SELECT") else c.execute(text(sql), params)


def _apply(p, sql: str | None = None, *, as_role: str | None = None) -> None:
    sql = sql if sql is not None else migration().read_text(encoding="utf-8")
    with p.admin_engine.connect() as c:
        raw = c.connection.dbapi_connection
        try:
            with raw.cursor() as cur:
                if as_role:
                    cur.execute(f"SET ROLE {as_role}")
                cur.execute(sql)
            raw.commit()
        except BaseException:
            raw.rollback()
            raise
        finally:
            with raw.cursor() as cur:
                cur.execute("RESET ROLE")
            raw.commit()


def _skip_without_superuser(p) -> None:
    """A7 and A8 run the file AS a runner role that is a member of the owner.
    The login must then SET ROLE to the runner, so it must be a member of the
    runner too. That is a circular grant, which Postgres refuses to any login
    that is not a superuser (Cloud SQL's ``postgres``). A superuser needs no
    membership, so CI never skips here. A skip is not a pass (AROH-1i 2c-g,
    task 5228)."""
    with p.admin_engine.connect() as c:
        if not session_is_superuser(c):
            pytest.skip(
                "the login is not a superuser (as on Cloud SQL): it may not SET ROLE to a "
                "runner that is a member of the login, and this test needs that")


def _owner(p) -> str:
    return str(_run(p, "SELECT current_user AS u")[0].u)


def _drop_probes(p) -> None:
    _run(p, f"DROP TABLE IF EXISTS public.{TABLE}")
    _run(p, f"DROP SEQUENCE IF EXISTS public.{SEQ}")
    _run(p, f"DROP FUNCTION IF EXISTS public.{FN}()")
    _run(p, "DROP TABLE IF EXISTS public.sec_anon_probe_two")


def _grants_of_public(p, role: str) -> list[str]:
    """Every grant the role holds on a relation or a function of ``public``."""
    rows = _run(p, """
        SELECT DISTINCT 'relation ' || c.relname AS what FROM pg_class c,
               LATERAL aclexplode(c.relacl) a
         WHERE c.relnamespace = 'public'::regnamespace
           AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = :r)
        UNION ALL
        SELECT DISTINCT 'function ' || f.proname FROM pg_proc f,
               LATERAL aclexplode(f.proacl) a
         WHERE f.pronamespace = 'public'::regnamespace
           AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = :r)
        ORDER BY 1""", r=role)
    return [str(r.what) for r in rows]


def _default_entries(p, role: str) -> list[str]:
    rows = _run(p, """
        SELECT DISTINCT d.defaclobjtype AS kind FROM pg_default_acl d,
               LATERAL aclexplode(d.defaclacl) a
         WHERE d.defaclnamespace = 'public'::regnamespace
           AND a.grantee = (SELECT oid FROM pg_roles WHERE rolname = :r)
        ORDER BY 1""", r=role)
    return [str(r.kind) for r in rows]


@pytest.fixture
def probe(promoted):  # noqa: F811
    """The two roles, a keep role, three probes, each given to every role, and
    default privileges that hand a new table to both Supabase roles."""
    p = promoted
    for role in (*ROLES, KEEP):
        _run(p, f"DO $$ BEGIN CREATE ROLE {role} NOLOGIN; "
                "EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$")
    _drop_probes(p)
    _run(p, f"CREATE TABLE public.{TABLE} (id int)")
    _run(p, f"CREATE SEQUENCE public.{SEQ}")
    _run(p, f"CREATE FUNCTION public.{FN}() RETURNS int LANGUAGE sql AS 'SELECT 1'")
    for role in (*ROLES, KEEP):
        _run(p, f"GRANT ALL ON public.{TABLE} TO {role}")
        _run(p, f"GRANT ALL ON SEQUENCE public.{SEQ} TO {role}")
        _run(p, f"GRANT EXECUTE ON FUNCTION public.{FN}() TO {role}")
    owner = _owner(p)
    for role in ROLES:
        for kind in ("TABLES", "SEQUENCES", "FUNCTIONS"):
            _run(p, f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} IN SCHEMA public "
                    f"GRANT ALL ON {kind} TO {role}")
    yield p
    _drop_probes(p)
    for role in ROLES:
        for kind in ("TABLES", "SEQUENCES", "FUNCTIONS"):
            _run(p, f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} IN SCHEMA public "
                    f"REVOKE ALL ON {kind} FROM {role}")


def test_a0_the_probe_starts_with_grants(probe) -> None:
    """The setup is real. Without it every later test would pass for nothing."""
    for role in ROLES:
        assert len(_grants_of_public(probe, role)) >= 3
        assert _default_entries(probe, role) == ["S", "f", "r"]


def test_a1_neither_role_holds_a_grant_after_the_file(probe) -> None:
    _apply(probe)
    for role in ROLES:
        assert [g for g in _grants_of_public(probe, role) if g.startswith("relation")] == []


def test_a2_neither_role_may_run_a_function(probe) -> None:
    _apply(probe)
    for role in ROLES:
        assert [g for g in _grants_of_public(probe, role) if g.startswith("function")] == []


def test_a3_a_new_table_gets_no_grant(probe) -> None:
    _apply(probe)
    for role in ROLES:
        assert _default_entries(probe, role) == []
    _run(probe, "CREATE TABLE public.sec_anon_probe_two (id int)")
    for role in ROLES:
        assert not [g for g in _grants_of_public(probe, role) if "sec_anon_probe_two" in g]


def test_a4_a_grant_to_another_role_stays(probe) -> None:
    _apply(probe)
    kept = _grants_of_public(probe, KEEP)
    assert f"relation {TABLE}" in kept
    assert f"relation {SEQ}" in kept
    assert f"function {FN}" in kept


def test_a5_the_file_runs_twice(probe) -> None:
    _apply(probe)
    _apply(probe)
    for role in ROLES:
        assert _grants_of_public(probe, role) == []
        assert _default_entries(probe, role) == []


def test_a6_a_missing_role_is_skipped(probe) -> None:
    """A database with no ``anon`` (Cloud SQL, the dev ladder) runs the file.
    The roles are cluster-wide and other tests use them, so the test never
    drops one. It runs a copy of the file that names two roles that do not
    exist, and it checks that the real roles keep their grants."""
    sql = migration().read_text(encoding="utf-8")
    assert sql.count("'anon', 'authenticated'") >= 3
    ghost = sql.replace("'anon', 'authenticated'", "'sec_anon_ghost_a', 'sec_anon_ghost_b'")
    _apply(probe, ghost)
    for role in ROLES:
        assert len(_grants_of_public(probe, role)) >= 3, "the ghost run touched a real role"


def test_a7_a_grant_of_another_grantor_fails_the_file(probe) -> None:
    """REVOKE removes only a grant that the runner (or a role it acts for) made.
    A grant of another grantor stays, with a WARNING that the runner hides. The
    last block of the file finds it and fails, so a ledger line cannot say
    "applied" while ``anon`` still reads a table. The failure rolls back all."""
    p = probe
    _skip_without_superuser(p)
    runner, other, table = "sec_anon_runner", "sec_anon_other", "sec_anon_foreign"
    for role in (runner, other):
        _run(p, f"DO $$ BEGIN CREATE ROLE {role} NOLOGIN NOSUPERUSER; "
                "EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$")
    _run(p, f"GRANT {_owner(p)} TO {runner}")
    _run(p, f"DROP TABLE IF EXISTS public.{table}")
    try:
        _run(p, f"CREATE TABLE public.{table} (id int)")
        _run(p, f"ALTER TABLE public.{table} OWNER TO {other}")
        _run(p, f"GRANT USAGE ON SCHEMA public TO {other}")
        with p.admin_engine.begin() as c:
            c.execute(text(f"SET LOCAL ROLE {other}"))
            c.execute(text(f"GRANT SELECT ON public.{table} TO anon, {runner}"))
        with pytest.raises(Exception) as err:
            _apply(p, as_role=runner)
        assert "SEC-ANON: grants remain on tables, views or columns" in str(err.value)
        assert f"anon on {table}" in str(err.value)
        # The file ran in one transaction: the revoke before the check rolled back.
        assert f"relation {TABLE}" in _grants_of_public(p, "anon")
    finally:
        _run(p, f"DROP TABLE IF EXISTS public.{table}")
        _run(p, f"REVOKE ALL ON SCHEMA public FROM {other}")
        _run(p, f"DROP ROLE IF EXISTS {runner}")
        _run(p, f"DROP ROLE IF EXISTS {other}")


def test_a8_a_dropped_column_grant_and_an_unreachable_table_do_not_block(probe) -> None:
    """A grant on a dropped column cannot be revoked, so the check ignores it.
    A table that the runner holds no privilege on must not stop the bulk REVOKE:
    the file falls back to one REVOKE for each object and still clears the rest."""
    p = probe
    _skip_without_superuser(p)
    runner, other = "sec_anon_runner2", "sec_anon_other2"
    for role in (runner, other):
        _run(p, f"DO $$ BEGIN CREATE ROLE {role} NOLOGIN NOSUPERUSER; "
                "EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$")
    _run(p, f"GRANT {_owner(p)} TO {runner}")
    _run(p, "DROP TABLE IF EXISTS public.sec_anon_dropcol, public.sec_anon_noaccess")
    try:
        _run(p, "CREATE TABLE public.sec_anon_dropcol (a int, b int)")
        _run(p, "GRANT SELECT (b) ON public.sec_anon_dropcol TO anon")
        _run(p, "ALTER TABLE public.sec_anon_dropcol DROP COLUMN b")
        _run(p, "CREATE TABLE public.sec_anon_noaccess (id int)")
        _run(p, "REVOKE ALL ON public.sec_anon_noaccess FROM anon, authenticated")
        _run(p, f"ALTER TABLE public.sec_anon_noaccess OWNER TO {other}")
        _apply(p, as_role=runner)
        assert [g for g in _grants_of_public(p, "anon") if TABLE in g] == []
    finally:
        _run(p, "DROP TABLE IF EXISTS public.sec_anon_dropcol, public.sec_anon_noaccess")
        _run(p, f"DROP ROLE IF EXISTS {runner}")
        _run(p, f"DROP ROLE IF EXISTS {other}")


def test_a9_a_procedure_is_revoked_and_the_fallback_survives_it(probe) -> None:
    """PG16 ``ALL FUNCTIONS`` skips a procedure. The file uses ``ALL ROUTINES``,
    and the per-object fallback names a ROUTINE, so a procedure neither keeps a
    grant nor aborts the file."""
    p = probe
    _run(p, "DROP PROCEDURE IF EXISTS public.sec_anon_proc()")
    try:
        _run(p, "CREATE PROCEDURE public.sec_anon_proc() LANGUAGE sql AS 'SELECT 1'")
        _run(p, "GRANT EXECUTE ON PROCEDURE public.sec_anon_proc() TO anon, authenticated")
        _apply(p)
        for role in ROLES:
            assert "function sec_anon_proc" not in _grants_of_public(p, role)
    finally:
        _run(p, "DROP PROCEDURE IF EXISTS public.sec_anon_proc()")
