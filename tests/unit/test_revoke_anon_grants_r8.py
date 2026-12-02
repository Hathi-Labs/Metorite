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
* **A6** a refused role (no ``anon`` on this database) is skipped, no error.

R7, the mutations. Each one turns a test here red:

* S1 drop the ``ALL TABLES`` revoke -> ``test_a1_neither_role_holds_a_grant_after_the_file``.
* S2 drop the ``ALL SEQUENCES`` revoke -> ``test_a1_neither_role_holds_a_grant_after_the_file``.
* S3 drop the ``ALL FUNCTIONS`` revoke -> ``test_a2_neither_role_may_run_a_function``.
* S4 drop the ``ALTER DEFAULT PRIVILEGES`` block -> ``test_a3_a_new_table_gets_no_grant``.
* S5 make the revoke hit every role -> ``test_a4_a_grant_to_another_role_stays``.
* S6 drop the ``authenticated`` name from the loop ->
  ``test_a1_neither_role_holds_a_grant_after_the_file``.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_revoke_anon_grants_r8.py -v -rs
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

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


def _apply(p) -> None:
    with p.admin_engine.connect() as c:
        with c.connection.dbapi_connection.cursor() as cur:
            cur.execute(migration().read_text(encoding="utf-8"))
        c.connection.dbapi_connection.commit()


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
        _run(p, f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} IN SCHEMA public "
                f"GRANT ALL ON TABLES TO {role}")
    yield p
    _drop_probes(p)
    for role in ROLES:
        _run(p, f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} IN SCHEMA public "
                f"REVOKE ALL ON TABLES FROM {role}")


def test_a0_the_probe_starts_with_grants(probe) -> None:
    """The setup is real. Without it every later test would pass for nothing."""
    for role in ROLES:
        assert len(_grants_of_public(probe, role)) >= 3
        assert _default_entries(probe, role) == ["r"]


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
    """On a database with no ``anon`` (Cloud SQL, the dev ladder) the file runs.
    The roles are cluster-wide, so the test drops one only when nothing else in
    the cluster depends on it."""
    p = probe
    _drop_probes(p)
    for role in ROLES:
        _run(p, f"ALTER DEFAULT PRIVILEGES FOR ROLE {_owner(p)} IN SCHEMA public "
                f"REVOKE ALL ON TABLES FROM {role}")
    _run(p, "DROP ROLE IF EXISTS authenticated")
    try:
        _apply(p)
        assert _run(p, "SELECT 1 FROM pg_roles WHERE rolname = 'authenticated'") == []
    finally:
        _run(p, "DO $$ BEGIN CREATE ROLE authenticated NOLOGIN; "
                "EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$")
