"""R8: the cross-tenant lookups work where no role has BYPASSRLS (AROH-1c).

Task 4416 (epic 4236). Migration 550 moves the 9 cross-tenant SECURITY
DEFINER lookups to the NOLOGIN role ``acb_definer``, with one ``USING (true)``
SELECT policy on each table that they read. ``tests/unit/_definer_lookups.py``
names the 9 and their tables.

**What this file proves, on a REAL, fully phase-4-promoted catalog:**

1. **The catalog fence (R7).** Each SECURITY DEFINER function in ``public``
   that names a FORCE RLS table is owned by ``acb_definer`` with a definer
   policy on each such table, or it is on the tenant-bound list and checks the
   bind. ``acb_definer`` has no power and no member that inherits it. Two
   mutation tests prove the fence goes red.
2. **Supabase-like (the owner bypasses RLS, as in CI):** each of the 9 lookups,
   called by a role with no bypass, finds the OTHER org's row: with no tenant
   bound, with ``app.tenant_id`` empty (``''``, the state of a pooled
   connection after a bound transaction), and with another org bound. So the
   grants are complete and production's answers do not change.
3. **Cloud SQL, emulated on any Postgres:** a copy of the catalog where a
   NON-superuser, NON-bypass role owns every object, and 550's grants and
   policies are gone. There the lookups see nothing (the live defect). Then
   that owner applies 550 itself, the lookups work, the owner still reads no
   row through FORCE RLS, and a second run of 550 changes nothing.

On a real Cloud SQL server (the admin is not a superuser), part 3 cannot
emulate, because it needs a superuser. Parts 1 and 2 then run on the real
platform, and they are the proof.

The template that ``_clone_promoted_database`` copies applies the ladder
(with 550) and THEN ``generated/``, the order of every real build. So a grant
on a column that only ``generated/01`` adds would fail here.

Run::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5444/acb_tenant \\
        uv run pytest tests/unit/test_definer_lookups_r8.py -v -rs
"""

from __future__ import annotations

import hashlib
import re
import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from tests.unit import _definer_lookups as dl
from tests.unit._tenant_ladder import owner_parity
from tests.unit.test_h3_rls_promotion_rehearsal import (
    _DB_GATE,
    _URL,
    _clone_promoted_database,
)

pytestmark = _DB_GATE

#: Suite-private names: a role is cluster-wide (see the rehearsal suite).
_APP = "acb_app_defl"
_APP_PW = "defl_scratch_pw"
_OWNER = "acb_owner_defl"
_OWNER_PW = "defl_owner_scratch_pw"
#: A second owner that did not make acb_definer (Cloud SQL: `postgres` beside `acb`).
_OWNER2 = "acb_owner2_defl"
_OWNER2_PW = "defl_owner2_scratch_pw"
#: A role that the owner grants EXECUTE to, after 550.
_PROBE = "acb_probe_defl"

#: The tenant-bound definer functions. Each touches only rows of the org that
#: app.tenant_id binds, so the tenant policy admits them for the owner. The
#: first two raise with no bind. `email_search_ids` (FS-5b, D264, migration
#: 670) returns no row with no bind, and it is the ONE definer that reads
#: `email_messages` (`test_email_search_ids_source.py`). The body must hold
#: this bind check.
_TENANT_BOUND = {
    "record_detached_purges(uuid)",
    "failure_tally(text,text,text,text,text,text,text,text,integer)",
    "email_search_ids(uuid[],tsquery,integer,timestamp with time zone,"
    "timestamp with time zone)",
}
_BIND_CHECK = "current_setting('app.tenant_id', true)"

_FP = "def1def1def1def1"


# ── The world ──────────────────────────────────────────────────────────────


def _engine(url: Any) -> Any:
    return create_engine(url, future=True, poolclass=NullPool)


def _drop_database(admin_url: Any, name: str) -> None:
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        with maint.connect() as c:
            c.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": name})
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
    finally:
        maint.dispose()


def _make_app_role(admin: Any, database: str) -> None:
    """A role with no bypass, as ``acb_app`` is. The statement names no
    SUPERUSER or BYPASSRLS, because a Cloud SQL owner may not name them; the
    assert after it proves that the role has neither."""
    with admin.begin() as c:
        c.execute(text(
            f"DO $$ BEGIN CREATE ROLE {_APP} LOGIN; "
            f"EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$;"))
        c.execute(text(
            f"ALTER ROLE {_APP} WITH LOGIN PASSWORD '{_APP_PW}' "
            f"NOCREATEDB NOCREATEROLE INHERIT"))
        c.execute(text(f'GRANT CONNECT ON DATABASE "{database}" TO {_APP}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP}"))
        c.execute(text(f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {_APP}"))
        row = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = :r"),
            {"r": _APP}).one()
    assert tuple(row) == (False, False)


def _grant_execute(admin: Any) -> None:
    """The lookups go to the app role. As their owner, because a Cloud SQL
    owner holds acb_definer with SET and without INHERIT."""
    with admin.begin() as c:
        owners = {r[0] for r in c.execute(text(
            "SELECT DISTINCT pg_get_userbyid(proowner) FROM pg_proc "
            "WHERE oid = ANY (CAST(:fns AS regprocedure[]))"),
            {"fns": [f"public.{f}" for f in dl.ALL_LOOKUPS]})}
        role_switch = owners == {dl.ROLE}
        if role_switch:
            c.execute(text(f"SET LOCAL ROLE {dl.ROLE}"))
        for fn in dl.ALL_LOOKUPS:
            c.execute(text(f"GRANT EXECUTE ON FUNCTION public.{fn} TO {_APP}"))


def _seed(admin: Any) -> SimpleNamespace:
    """Three orgs. Each row goes in with its own tenant bound, so the seed works
    for an owner that FORCE RLS binds (Cloud SQL) and for a superuser."""
    orgs = [str(uuid.uuid4()) for _ in range(3)]
    keys: dict[str, dict[str, str]] = {}
    with admin.begin() as c:
        for i, org in enumerate(orgs):
            c.execute(text(
                "INSERT INTO organization (id, slug, display_name) "
                "VALUES (CAST(:o AS uuid), :s, :s)"), {"o": org, "s": f"defl-{i}-{org[:8]}"})
    for i, org in enumerate(orgs):
        k = {
            "chat": f"defl-chat-{org}",
            "pnid": f"defl-pnid-{org}",
            "wa": f"91900000{i}{i}{i}{i}",
            "code": f"defl-code-{org}",
            "install": str(9_000_000 + i),
            "gmail": f"gmail-{i}-{org[:8]}@defl.test",
            "drive": f"drive-{i}-{org[:8]}@defl.test",
            "meeting": str(uuid.uuid4()),
            "waba": f"77000000{i}{i}{i}{i}",
            # STU-O1: the SHA-256 of a door token of this org.
            "door": hashlib.sha256(f"defl-door-{org}".encode()).hexdigest(),
        }
        keys[org] = k
        with admin.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            p = {"o": org, **k}
            c.execute(text(
                "INSERT INTO chat_session (id, organization_id) "
                "VALUES (:chat, CAST(:o AS uuid))"), p)
            c.execute(text(
                "INSERT INTO wa_accounts (organization_id, user_id, phone_number, "
                "phone_number_id, credentials_encrypted, provider) VALUES "
                "(CAST(:o AS uuid), 'defl@defl.test', :wa, :pnid, 'x', 'cloud_api')"), p)
            # WB-1b: a verified org number, for wa_org_accounts_for_waba_id.
            c.execute(text(
                "INSERT INTO wa_accounts (organization_id, owner_kind, user_id, "
                "phone_number, phone_number_id, waba_id, credentials_encrypted, "
                "provider, waba_verified_at) VALUES (CAST(:o AS uuid), 'org', NULL, "
                ":wa, 'defl-org-' || :pnid, :waba, 'x', 'cloud_api', now())"), p)
            c.execute(text(
                "INSERT INTO whatsapp_member_links (organization_id, member_email, "
                "status, wa_id, is_current) VALUES "
                "(CAST(:o AS uuid), :gmail, 'active', :wa, true)"), p)
            c.execute(text(
                "INSERT INTO whatsapp_member_links (organization_id, member_email, "
                "status, code_hash, code_expires_at) VALUES "
                "(CAST(:o AS uuid), :drive, 'pending', :code, now() + interval '1 hour')"), p)
            c.execute(text(
                "INSERT INTO integration_connections (organization_id, provider, "
                "owning_app, status, provider_meta) VALUES "
                "(CAST(:o AS uuid), 'github', 'defl', 'connected', "
                " jsonb_build_object('installation_id', CAST(:install AS text)))"), p)
            c.execute(text(
                "INSERT INTO integration_connections (organization_id, provider, "
                "owning_app, status, provider_meta) VALUES "
                "(CAST(:o AS uuid), 'google_drive', 'defl', 'connected', "
                " jsonb_build_object('account_email', CAST(:drive AS text)))"), p)
            c.execute(text(
                "INSERT INTO email_accounts (organization_id, user_id, email_address, "
                "provider, credentials_encrypted) VALUES "
                "(CAST(:o AS uuid), 'defl@defl.test', :gmail, 'gmail', 'x')"), p)
            c.execute(text(
                "INSERT INTO meeting (id, organization_id, platform, start_at, status) "
                "VALUES (CAST(:meeting AS uuid), CAST(:o AS uuid), 'meet', now(), 'ready')"), p)
            c.execute(text(
                "INSERT INTO public_doors (organization_id, kind, ref_id, token_hash) "
                "VALUES (CAST(:o AS uuid), 'defl_form', CAST(:meeting AS uuid), :door)"), p)
            c.execute(text(
                "INSERT INTO failure_org_days (organization_id, fingerprint, day) "
                "VALUES (CAST(:o AS uuid), :fp, (now() AT TIME ZONE 'UTC')::date)"),
                {**p, "fp": _FP})
    with admin.begin() as c:
        c.execute(text("DELETE FROM failure_config"))
        c.execute(text(
            "INSERT INTO failure_config (internal_org) VALUES (CAST(:o AS uuid))"),
            {"o": orgs[0]})
    return SimpleNamespace(a=orgs[0], b=orgs[1], c=orgs[2], keys=keys)


@pytest.fixture(scope="module")
def catalog() -> Iterator[SimpleNamespace]:
    """A copy of the promoted template (ladder with 550, then generated/)."""
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_defl"
    _clone_promoted_database(admin_url, dedicated)
    url = admin_url.set(database=dedicated)
    admin = _engine(url)
    try:
        with admin.connect() as c:
            is_super = bool(c.execute(text(
                "SELECT rolsuper FROM pg_roles WHERE rolname = current_user")).scalar())
        _make_app_role(admin, dedicated)
        _grant_execute(admin)
        seed = _seed(admin)
        # R4 (AROH-1i): the seed above is the only unbound write. The tenant-bound
        # definer functions (failure_tally, record_detached_purges) and the owner
        # fences below read the owner as FORCE RLS binds it, as on Cloud SQL.
        with admin.begin() as c:
            owner_parity(c, drop=True)
        yield SimpleNamespace(
            admin=admin, admin_url=admin_url, database=dedicated, is_super=is_super,
            app_url=url.set(username=_APP, password=_APP_PW), seed=seed)
    finally:
        admin.dispose()
        _drop_database(admin_url, dedicated)


# ── The lookups, called as a role with no bypass ──────────────────────────


def _lookups(seed: SimpleNamespace) -> dict[str, tuple[str, dict[str, Any], Any]]:
    """For each lookup: the call, its parameters (all aimed at org B's rows) and
    the answer that only a read across tenants gives."""
    b, k = seed.b, seed.keys[seed.b]
    return {
        "chat_session_exists(text)": (
            "SELECT public.chat_session_exists(:x)", {"x": k["chat"]}, True),
        "wa_account_for_phone_number_id(text)": (
            "SELECT organization_id::text FROM public.wa_account_for_phone_number_id(:x)",
            {"x": k["pnid"]}, b),
        "whatsapp_member_links_for_phone(text)": (
            "SELECT organization_id::text FROM public.whatsapp_member_links_for_phone(:x)",
            {"x": k["wa"]}, b),
        "whatsapp_member_link_for_code(text,text)": (
            "SELECT organization_id::text FROM public.whatsapp_member_link_for_code(:x, :y)",
            {"x": k["code"], "y": "919999999999"}, b),
        "github_installation_org(bigint)": (
            "SELECT organization_id::text FROM public.github_installation_org(CAST(:x AS bigint))",
            {"x": k["install"]}, b),
        "email_gmail_grant_shared(text,uuid)": (
            "SELECT public.email_gmail_grant_shared(:x, NULL)", {"x": k["gmail"]}, True),
        "kb_google_drive_grant_shared(text,uuid)": (
            "SELECT public.kb_google_drive_grant_shared(:x, NULL)", {"x": k["drive"]}, True),
        "notes_meeting_org(uuid)": (
            "SELECT organization_id::text FROM public.notes_meeting_org(CAST(:x AS uuid))",
            {"x": k["meeting"]}, b),
        # Three orgs saw the fingerprint. Only a read of every org counts 3: an
        # owner that sees its own org alone answers '<3'.
        "failure_org_band(text)": (
            "SELECT public.failure_org_band(:x)", {"x": _FP}, "3"),
        # WB-1b: a later lookup (dl.LATER_LOOKUPS), in the steps of 550.
        "wa_org_accounts_for_waba_id(text)": (
            "SELECT organization_id::text FROM public.wa_org_accounts_for_waba_id(:x)",
            {"x": k["waba"]}, b),
        # STU-O1: a later lookup whose table has its own policy (LATER_POLICY_TABLES).
        "public_door_for_token(text)": (
            "SELECT organization_id::text FROM public.public_door_for_token(:x)",
            {"x": k["door"]}, b),
    }


#: unbound: a new connection. empty: app.tenant_id reads '' after a bound
#: transaction on the same connection (the live state of a pooled connection).
#: other: org A is bound, and the lookup asks for org B.
_CONTEXTS = ("unbound", "empty", "other")


def _call(app_url: Any, sql: str, params: dict[str, Any], context: str, bind: str) -> Any:
    eng = _engine(app_url)
    try:
        with eng.connect() as c:
            if context == "empty":
                with c.begin():
                    c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": bind})
            with c.begin():
                if context == "empty":
                    assert c.execute(text(
                        "SELECT current_setting('app.tenant_id', true)")).scalar() == ""
                if context == "other":
                    c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": bind})
                return c.execute(text(sql), params).scalar()
    finally:
        eng.dispose()


def _cases() -> list[tuple[str, str]]:
    out = []
    for fn in dl.ALL_LOOKUPS:
        # failure_org_band runs only for the internal org (org A), bound.
        contexts = ("other",) if fn == "failure_org_band(text)" else _CONTEXTS
        out.extend((fn, ctx) for ctx in contexts)
    return out


@pytest.mark.parametrize(("fn", "context"), _cases())
def test_each_lookup_reads_across_tenants_with_no_bypass(catalog, fn: str, context: str) -> None:
    sql, params, want = _lookups(catalog.seed)[fn]
    got = _call(catalog.app_url, sql, params, context, bind=catalog.seed.a)
    assert got == want, f"{fn} [{context}] gave {got!r}, the cross-tenant answer is {want!r}"


def test_the_app_role_reads_no_row_of_a_definer_table_unbound(catalog) -> None:
    eng = _engine(catalog.app_url)
    try:
        with eng.connect() as c:
            for t in dl.ALL_POLICY_TABLES:
                assert c.execute(text(f"SELECT count(*) FROM public.{t}")).scalar() == 0, t
    finally:
        eng.dispose()


# ── The catalog fence (R7) ─────────────────────────────────────────────────


def _violations(c: Any) -> list[str]:
    """Every way the catalog breaks the rule of 550. Empty means it holds."""
    out: list[str] = []
    force = {r[0] for r in c.execute(text(
        "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace "
        "AND relkind IN ('r', 'p') AND relforcerowsecurity"))}
    covered = {r[0] for r in c.execute(text(
        "SELECT c.relname FROM pg_policy p JOIN pg_class c ON c.oid = p.polrelid "
        "WHERE p.polpermissive AND p.polcmd IN ('r', '*') "
        f"AND '{dl.ROLE}'::regrole = ANY (p.polroles) "
        "AND pg_get_expr(p.polqual, p.polrelid) = 'true'"))}
    owned: set[str] = set()
    for sig, owner, src in c.execute(text(
            "SELECT p.oid::regprocedure::text, pg_get_userbyid(p.proowner), p.prosrc "
            "FROM pg_proc p WHERE p.prosecdef "
            "AND p.pronamespace = 'public'::regnamespace")):
        sig = sig.removeprefix("public.")
        if owner == dl.ROLE:
            owned.add(sig)
        names = set(re.findall(r"\bpublic\.([a-z_][a-z0-9_]*)", src)) & force
        if not names:
            continue
        if owner == dl.ROLE:
            out += [f"{sig}: reads {t} (FORCE RLS) with no {dl.ROLE} policy"
                    for t in sorted(names - covered)]
        elif sig in _TENANT_BOUND:
            if _BIND_CHECK not in src:
                out.append(f"{sig}: on the tenant-bound list, but it checks no bind")
        else:
            out.append(f"{sig}: owned by {owner}, reads FORCE RLS {sorted(names)} "
                       f"with no {dl.ROLE} policy (it sees no row where no role bypasses)")
    if owned != set(dl.ALL_LOOKUPS):
        out.append(f"{dl.ROLE} owns {sorted(owned)}, not the 9 lookups and the later ones")
    restrictive = [r[0] for r in c.execute(text(
        "SELECT c.relname FROM pg_policy p JOIN pg_class c ON c.oid = p.polrelid "
        "WHERE NOT p.polpermissive AND c.relname = ANY (:t)"), {"t": list(dl.ALL_POLICY_TABLES)})]
    out += [f"{t}: a RESTRICTIVE policy, which the guard does not read" for t in restrictive]
    power = c.execute(text(
        "SELECT rolsuper OR rolbypassrls OR rolreplication OR rolcanlogin "
        "OR rolcreatedb OR rolcreaterole FROM pg_roles WHERE rolname = :r"),
        {"r": dl.ROLE}).scalar()
    if power is not False:
        out.append(f"{dl.ROLE} is missing or has a power it must not have")
    # Directly or through another role: pg_has_role(.., 'USAGE') follows INHERIT.
    inheritors = [r[0] for r in c.execute(text(
        "SELECT r.rolname FROM pg_roles r "
        f"WHERE r.rolname <> '{dl.ROLE}' AND NOT (r.rolsuper OR r.rolbypassrls) "
        f"AND pg_has_role(r.oid, '{dl.ROLE}'::regrole, 'USAGE')"))]
    out += [f"{r} inherits {dl.ROLE}" for r in inheritors]
    return out


def test_the_catalog_fence_holds(catalog) -> None:
    with catalog.admin.connect() as c:
        assert _violations(c) == []


def test_the_fence_goes_red_when_a_definer_policy_is_gone(catalog) -> None:
    with catalog.admin.connect() as c:
        tx = c.begin()
        try:
            c.execute(text("DROP POLICY chat_session_definer_read ON public.chat_session"))
            found = _violations(c)
        finally:
            tx.rollback()
    assert any(v.startswith("chat_session_exists(text): reads chat_session") for v in found), found


def test_the_fence_goes_red_on_an_owner_definer_that_reads_force_rls(catalog) -> None:
    with catalog.admin.connect() as c:
        tx = c.begin()
        try:
            c.execute(text(
                "CREATE FUNCTION public.defl_mutant() RETURNS bigint LANGUAGE sql "
                "STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp "
                "AS 'SELECT count(*) FROM public.chat_session'"))
            found = _violations(c)
        finally:
            tx.rollback()
    assert any(v.startswith("defl_mutant(): owned by") for v in found), found


def test_the_definer_role_is_narrow(catalog) -> None:
    with catalog.admin.connect() as c:
        assert c.execute(text(
            "SELECT has_schema_privilege(:r, 'public', 'CREATE')"), {"r": dl.ROLE}).scalar() is False
        writes = [r[0] for r in c.execute(text(
            "SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace "
            "AND c.relkind IN ('r', 'p') AND (has_table_privilege(:r, c.oid, 'INSERT') "
            "OR has_table_privilege(:r, c.oid, 'UPDATE') "
            "OR has_table_privilege(:r, c.oid, 'DELETE'))"), {"r": dl.ROLE})]
        reads = {r[0] for r in c.execute(text(
            "SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace "
            "AND c.relkind IN ('r', 'p') AND has_table_privilege(:r, c.oid, 'SELECT')"),
            {"r": dl.ROLE})}
        policies = c.execute(text(
            "SELECT c.relname, p.polcmd, pg_get_expr(p.polqual, p.polrelid), "
            "p.polroles = ARRAY[CAST(:r AS regrole)::oid] "
            "FROM pg_policy p JOIN pg_class c ON c.oid = p.polrelid "
            "WHERE p.polname LIKE '%\\_definer\\_read' ORDER BY 1"), {"r": dl.ROLE}).all()
        app_member = c.execute(text(
            "SELECT pg_has_role(:a, :r, 'MEMBER')"), {"a": _APP, "r": dl.ROLE}).scalar()
    assert writes == []
    assert reads == set(dl.ALL_SELECT_TABLES)
    assert [tuple(p) for p in policies] == [(t, "r", "true", True) for t in dl.ALL_POLICY_TABLES]
    assert app_member is False


# ── Cloud SQL, emulated: a non-superuser, non-bypass owner ─────────────────


def _emulate_cloud_sql_owner(admin: Any, database: str) -> None:
    """Give every public object to a role with no bypass, and take 550's grants
    and policies away. The catalog is then the one that Cloud SQL had before
    550: the owner is bound by FORCE RLS. The owner holds acb_definer WITH ADMIN
    and without SET or INHERIT, as the CREATEROLE user that made it does on PG16."""
    with admin.begin() as c:
        c.execute(text(
            f"DO $$ BEGIN CREATE ROLE {_OWNER} LOGIN; "
            f"EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$;"))
        alter_role(c, f"ALTER ROLE {_OWNER} WITH LOGIN PASSWORD '{_OWNER_PW}' "
            f"NOSUPERUSER NOBYPASSRLS NOREPLICATION CREATEROLE")
        c.execute(text(f'ALTER DATABASE "{database}" OWNER TO {_OWNER}'))
        c.execute(text(f"ALTER SCHEMA public OWNER TO {_OWNER}"))
        c.execute(text(f"""
            DO $$ DECLARE r record; BEGIN
              FOR r IN SELECT c.oid::regclass AS n, c.relkind FROM pg_class c
                        WHERE c.relnamespace = 'public'::regnamespace
                          AND c.relkind IN ('r', 'p', 'v', 'm', 'S')
                          AND NOT (c.relkind = 'S' AND EXISTS (
                                SELECT 1 FROM pg_depend d WHERE d.objid = c.oid
                                   AND d.deptype IN ('a', 'i')))
              LOOP
                EXECUTE format('ALTER %s %s OWNER TO {_OWNER}',
                  CASE r.relkind WHEN 'S' THEN 'SEQUENCE' WHEN 'v' THEN 'VIEW'
                       WHEN 'm' THEN 'MATERIALIZED VIEW' ELSE 'TABLE' END, r.n);
              END LOOP;
              FOR r IN SELECT p.oid::regprocedure AS n, p.prokind FROM pg_proc p
                        WHERE p.pronamespace = 'public'::regnamespace
                          AND NOT EXISTS (SELECT 1 FROM pg_depend d
                                           WHERE d.objid = p.oid AND d.deptype = 'e')
              LOOP
                EXECUTE format('ALTER %s %s OWNER TO {_OWNER}',
                  CASE r.prokind WHEN 'a' THEN 'AGGREGATE' WHEN 'p' THEN 'PROCEDURE'
                       ELSE 'FUNCTION' END, r.n);
              END LOOP;
            END $$;"""))
        for t in dl.ALL_POLICY_TABLES:
            c.execute(text(f"DROP POLICY IF EXISTS {t}_definer_read ON public.{t}"))
        c.execute(text(
            f"REVOKE ALL ON {', '.join('public.' + t for t in dl.ALL_SELECT_TABLES)} "
            f"FROM {dl.ROLE}"))
        c.execute(text(f"REVOKE ALL ON SCHEMA public FROM {dl.ROLE}"))
        c.execute(text(
            f"GRANT {dl.ROLE} TO {_OWNER} WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"))
        for fn in dl.ALL_LOOKUPS:
            c.execute(text(f"GRANT EXECUTE ON FUNCTION public.{fn} TO {_APP}"))


@pytest.fixture(scope="module")
def cloudsql(catalog) -> Iterator[SimpleNamespace]:
    if not catalog.is_super:
        pytest.skip("the admin is not a superuser, so this server IS the platform "
                    "with no bypass: the other tests of this file ran on it")
    admin_url = catalog.admin_url
    dedicated = f"{admin_url.database}_defl_csql"
    _clone_promoted_database(admin_url, dedicated)
    url = admin_url.set(database=dedicated)
    admin = _engine(url)
    try:
        _make_app_role(admin, dedicated)
        seed = _seed(admin)
        with admin.begin() as c:
            owner_parity(c, drop=True)
        _emulate_cloud_sql_owner(admin, dedicated)
        with admin.begin() as c:
            c.execute(text(
                f"DO $$ BEGIN CREATE ROLE {_OWNER2} LOGIN; "
                f"EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$;"))
            alter_role(c, f"ALTER ROLE {_OWNER2} WITH LOGIN PASSWORD '{_OWNER2_PW}' "
                f"NOSUPERUSER NOBYPASSRLS NOREPLICATION CREATEROLE")
            c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_OWNER2}'))
            c.execute(text(
                f"DO $$ BEGIN CREATE ROLE {_PROBE} NOLOGIN; "
                f"EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$;"))
        yield SimpleNamespace(
            admin=admin, seed=seed,
            app_url=url.set(username=_APP, password=_APP_PW),
            owner_url=url.set(username=_OWNER, password=_OWNER_PW),
            owner2_url=url.set(username=_OWNER2, password=_OWNER2_PW))
    finally:
        admin.dispose()
        _drop_database(admin_url, dedicated)
        maint = create_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
        try:
            with maint.connect() as c:
                for role in (_OWNER, _OWNER2, _PROBE):
                    c.execute(text(f"DROP ROLE IF EXISTS {role}"))
        finally:
            maint.dispose()


def _apply_550_as(url: Any) -> None:
    """550 and then each later lookup file, in the order of the ladder."""
    eng = _engine(url)
    try:
        with eng.connect() as c:
            with c.connection.dbapi_connection.cursor() as cur:
                cur.execute(dl.definer_migration().read_text(encoding="utf-8"))
            c.connection.dbapi_connection.commit()
            for path in dl.later_migrations():
                with c.connection.dbapi_connection.cursor() as cur:
                    cur.execute(path.read_text(encoding="utf-8"))
                c.connection.dbapi_connection.commit()
    finally:
        eng.dispose()


def test_a_cloud_sql_owner_applies_550_and_the_lookups_work(cloudsql) -> None:
    lookups = _lookups(cloudsql.seed)
    bind = cloudsql.seed.a

    # Before 550: the live defect. No lookup reads across tenants.
    for fn, (sql, params, want) in lookups.items():
        got = _call(cloudsql.app_url, sql, params, "other", bind=bind)
        assert got != want, f"{fn} read across tenants before 550: {got!r}"

    # The non-superuser owner applies 550, two times.
    _apply_550_as(cloudsql.owner_url)
    _apply_550_as(cloudsql.owner_url)

    for fn, (sql, params, want) in lookups.items():
        for context in ("unbound", "empty", "other"):
            if fn == "failure_org_band(text)" and context != "other":
                continue
            got = _call(cloudsql.app_url, sql, params, context, bind=bind)
            assert got == want, f"{fn} [{context}] gave {got!r} after 550"

    # FORCE RLS still binds the owner: the definer policies do not reach it.
    owner = _engine(cloudsql.owner_url)
    try:
        with owner.connect() as c:
            for t in dl.ALL_POLICY_TABLES:
                assert c.execute(text(f"SELECT count(*) FROM public.{t}")).scalar() == 0, t
            rows = c.execute(text(
                "SELECT m.inherit_option, m.set_option FROM pg_auth_members m "
                f"WHERE m.roleid = '{dl.ROLE}'::regrole AND m.member = current_user::regrole"
            )).all()
            assert rows and not any(r.inherit_option for r in rows), rows
            assert any(r.set_option for r in rows), rows
            assert _violations(c) == []
            # The owner may still grant EXECUTE on a lookup to an app role: 550
            # gives EXECUTE back to it WITH GRANT OPTION (it is no longer the
            # owner of the 9 on PG16+, because it holds acb_definer without INHERIT).
            c.execute(text(f"GRANT EXECUTE ON FUNCTION public.chat_session_exists(text) TO {_PROBE}"))
            assert c.execute(text(
                f"SELECT has_function_privilege('{_PROBE}', "
                "'public.chat_session_exists(text)', 'EXECUTE')")).scalar() is True
            c.commit()
    finally:
        owner.dispose()

    # A second owner that did not make acb_definer cannot join it. 550 stops
    # with the GRANT that the maker must run, and changes nothing.
    with pytest.raises(Exception, match=r"cannot join acb_definer.*GRANT acb_definer TO acb_owner2_defl"):
        _apply_550_as(cloudsql.owner2_url)
    with cloudsql.admin.connect() as c:
        assert _violations(c) == []
        assert c.execute(text(
            f"SELECT pg_has_role('{_OWNER2}', '{dl.ROLE}', 'MEMBER')")).scalar() is False
