"""Task 5167: a migration backfill must bind the tenant, or say why it need not.

R7: this test fails when a numbered migration in ``infra/postgres`` runs an
``UPDATE``, a ``DELETE FROM`` or a ``MERGE INTO`` on a row-level-secured table
at migration time, in a unit that does not bind ``app.tenant_id``.

Why: a migration runs as the database owner. On Metorite's VPS that login is a
superuser, so RLS does not apply. On Cloud SQL (aroh) the owner is not a
superuser and has no BYPASSRLS, so FORCE ROW LEVEL SECURITY binds it. After the
RLS promotion, an unbound backfill there sees 0 rows and changes nothing, with
no error. Migration 227 has this shape (task 5167). Migrations 221 and 297 show
the fix: a ``DO`` block that loops over ``organization`` and calls
``set_config('app.tenant_id', org::text, true)`` before the statement.

What counts:
- The RLS tables: each table with ``ENABLE ROW LEVEL SECURITY`` in
  ``generated/04_policies.sql`` or in a numbered migration.
- Code at migration time: each top-level statement and each ``DO`` block body.
  A function or procedure body runs later, in a bound session, so it is skipped.
- A unit is bound when it calls ``set_config('app.tenant_id', ...)``. A DO
  body that runs ``ALTER TABLE <t> DISABLE ROW LEVEL SECURITY`` and later
  ``ENABLE`` on the same table is free for that table only, as 206 and 233 are.
  A top-level statement is never bound.

The ways out for a new migration:
- loop per organization with the bind, as 221 and 297 do;
- or carry the marker ``-- rls-backfill-ok: <reason>``, with a reason of a few
  words, for example when the table is created empty in the same file.

``_BEFORE_THE_FENCE`` lists the files that had this shape when the fence came.
They ran on Metorite as a superuser, and on a fresh aroh database before the
promotion, on empty tables. The list may only shrink.

Limits, which a reviewer must still check:
- dynamic SQL (``EXECUTE format('UPDATE %I ...')``);
- a function or procedure that the migration calls at top level
  (``SELECT f()``, ``CALL p()``): its body runs unbound, but the scan skips it;
- one bind anywhere in a DO body clears the whole body;
- a read hidden in a view, a function or a ``USING`` clause is not seen;
- the DISABLE way out does not check the order of the statements, nor FORCE;
- ``SELECT ... INTO <new table>`` and ``REFRESH MATERIALIZED VIEW`` are not
  counted;
- a ``;`` inside a string literal splits a statement.

Task 5184 adds the read side. An unbound ``INSERT ... SELECT``, or a
``CREATE TABLE ... AS SELECT``, that reads an RLS table at migration time reads
0 rows on aroh and copies nothing, with no error. The same bind or the same
marker is the way out. ``_READS_BEFORE_THE_FENCE`` lists the files that had
this shape when that check came. It may only shrink.

Task 5185 adds the join side. An ``UPDATE ... FROM``, a ``DELETE ... USING`` or
a ``MERGE ... USING`` that reads an RLS table beside its own target finds 0 rows
on aroh, even when the target has no RLS (183 has one). The same ways out
apply, and ``_JOINS_BEFORE_THE_FENCE`` may only shrink.

Task 5207 adds the seed side. An unbound ``INSERT ... SELECT`` into an RLS
table fails on aroh with "new row violates row-level security policy", even
when the source has no RLS. ``org_role`` into ``org_role_permission`` has this
shape. The way out is the per-org loop with the bind (owner 2026-12-05, answer
a372dadf). ``_INSERTS_BEFORE_THE_FENCE`` may only shrink. The check does not
count an ``INSERT ... VALUES``, because a literal row names its own org.
"""
from __future__ import annotations

import functools
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATIONS = _ROOT / "infra" / "postgres"
_POLICIES = _MIGRATIONS / "generated" / "04_policies.sql"

_NUMBERED = re.compile(r"^\d{3,}_.+\.sql$")
_ENABLE = re.compile(
    r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?(?:public\.)?\"?([a-z_][a-z0-9_]*)\"?"
    r"\s+ENABLE\s+ROW\s+LEVEL\s+SECURITY", re.IGNORECASE)
_DOLLAR = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$")
_ROUTINE_HEAD = re.compile(r"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:FUNCTION|PROCEDURE)\b", re.IGNORECASE)
_DO_HEAD = re.compile(r"^\s*DO\b", re.IGNORECASE)
_WRITE = re.compile(
    r"\b(UPDATE|DELETE\s+FROM|MERGE\s+INTO)\s+(?:ONLY\s+)?(?:public\.)?\"?([a-z_][a-z0-9_]*)\"?",
    re.IGNORECASE)
# The word before UPDATE or DELETE in a trigger, a lock, a privilege or ON CONFLICT DO.
_NOT_A_WRITE = frozenset({"on", "for", "before", "after", "or", "of", "instead", "no", "key", "do"})
_BIND = re.compile(r"set_config\s*\(\s*'app\.tenant_id'", re.IGNORECASE)
# The other way out of a DO body: the owner turns RLS off on the very table,
# runs the statement and turns RLS on again, as 206 and 233 do.
_RLS_TOGGLE = re.compile(
    r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?(?:public\.)?\"?([a-z_][a-z0-9_]*)\"?"
    r"\s+(DISABLE|ENABLE)\s+ROW\s+LEVEL\s+SECURITY", re.IGNORECASE)
_MARKER = re.compile(r"^\s*--\s*rls-backfill-ok:\s*(.*)$", re.MULTILINE)  # a comment line only


def _strip_comments(sql: str) -> str:
    """Drop ``--`` line comments and ``/* */`` blocks. A ``--`` inside a quoted
    string is rare in this tree and would only hide text, never add it."""
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    return re.sub(r"--[^\n]*", " ", sql)


def _units(sql: str) -> list[tuple[str, bool]]:
    """(the code, True when it is a DO block body) for the code that runs at
    migration time. Function and procedure bodies, and other dollar-quoted text,
    are left out."""
    sql = _strip_comments(sql)
    units: list[tuple[str, bool]] = []
    top: list[str] = []
    pos = 0
    while True:
        m = _DOLLAR.search(sql, pos)
        if not m:
            top.append(sql[pos:])
            break
        end = sql.find(m.group(0), m.end())
        if end < 0:  # an unclosed quote: keep the rest as top-level text
            top.append(sql[pos:])
            break
        before = sql[pos:m.start()]
        head = before.rsplit(";", 1)[-1]
        body = sql[m.end():end]
        if _DO_HEAD.search(head) and not _ROUTINE_HEAD.search(head):
            units.append((body, True))
        top.append(before)
        top.append(" ")
        pos = end + len(m.group(0))
    units.extend((stmt, False) for stmt in "".join(top).split(";"))
    return units


_COPY_HEAD = re.compile(
    r"\bINSERT\s+INTO\b|\bCREATE\s+(?:UNLOGGED\s+|TEMP(?:ORARY)?\s+)?(?:TABLE|MATERIALIZED\s+VIEW)\b.*?\bAS\b",
    re.IGNORECASE | re.DOTALL)
_SOURCE = re.compile(
    r"\b(?:FROM|JOIN)\s+(?:ONLY\s+)?(?:public\.)?\"?([a-z_][a-z0-9_]*)\"?", re.IGNORECASE)
_FROM_LIST = re.compile(
    r"\bFROM\s+(.*?)(?=\bWHERE\b|\bGROUP\b|\bORDER\b|\bLIMIT\b|\bHAVING\b|\bUNION\b|\bON\b"
    r"|\bRETURNING\b|\b(?:LEFT|RIGHT|FULL|INNER|CROSS|NATURAL)\b|\bJOIN\b|[()]|$)",
    re.IGNORECASE | re.DOTALL)
_LIST_ITEM = re.compile(r"^\s*(?:ONLY\s+)?(?:public\.)?\"?([a-z_][a-z0-9_]*)\"?", re.IGNORECASE)


def _sources(stmt: str) -> list[str]:
    """Each table read with FROM or JOIN, and each later table of a comma join."""
    names = [m.group(1) for m in _SOURCE.finditer(stmt)]
    for m in _FROM_LIST.finditer(stmt):
        for item in m.group(1).split(",")[1:]:
            if (t := _LIST_ITEM.match(item)):
                names.append(t.group(1))
    return names


def _copies(code: str) -> list[str]:
    """The tables that a copy statement (INSERT ... SELECT or CREATE TABLE AS)
    reads with FROM or JOIN, one entry per statement and table."""
    out = []
    for stmt in code.split(";"):
        if not _COPY_HEAD.search(stmt) or not re.search(r"\bSELECT\b", stmt, re.IGNORECASE):
            continue
        out.extend(dict.fromkeys(n.lower() for n in _sources(stmt)))
    return out


_USING_LIST = re.compile(r"\bUSING\s+(?!\()(.*?)(?=\bWHERE\b|\bRETURNING\b|$)", re.IGNORECASE | re.DOTALL)


def _joins(code: str) -> list[str]:
    """The tables that an UPDATE ... FROM, a DELETE ... USING or a MERGE ... USING
    reads beside its own target, one entry per statement and table (task 5185)."""
    out = []
    for stmt in code.split(";"):
        targets = _writes(stmt)
        if not targets:
            continue
        names = _sources(stmt)
        for m in _USING_LIST.finditer(stmt):
            for item in m.group(1).split(","):
                if (t := _LIST_ITEM.match(item)):
                    names.append(t.group(1))
        out.extend(dict.fromkeys(n.lower() for n in names if n.lower() not in targets))
    return out


_INSERT_TARGET = re.compile(
    r"\bINSERT\s+INTO\s+(?:ONLY\s+)?(?:public\.)?\"?([a-z_][a-z0-9_]*)\"?"
    r"\s*(?:AS\s+[a-z_][a-z0-9_]*\s*)?(?:\([^()]*\)\s*)?(?:OVERRIDING\s+\w+\s+VALUE\s+)?"
    r"\(*\s*(?:SELECT|WITH|TABLE)\b",
    re.IGNORECASE)


def _inserts(code: str) -> list[str]:
    """The tables that an INSERT ... SELECT writes into, one entry per statement
    and table (task 5207). An INSERT ... VALUES is not counted."""
    out = []
    for stmt in code.split(";"):
        out.extend(dict.fromkeys(m.group(1).lower() for m in _INSERT_TARGET.finditer(stmt)))
    return out


def _writes(code: str) -> list[str]:
    out = []
    for m in _WRITE.finditer(code):
        prev = re.findall(r"[A-Za-z_]+", code[max(0, m.start() - 20):m.start()])
        if prev and prev[-1].lower() in _NOT_A_WRITE:
            continue
        out.append(m.group(2).lower())
    return out


@functools.cache
def _rls_tables() -> frozenset[str]:
    names = set(_ENABLE.findall(_POLICIES.read_text(encoding="utf-8")))
    for path in _migrations():
        names.update(_ENABLE.findall(path.read_text(encoding="utf-8-sig")))
    return frozenset(n.lower() for n in names)


@functools.cache
def _migrations() -> tuple[Path, ...]:
    return tuple(sorted(p for p in _MIGRATIONS.glob("*.sql") if _NUMBERED.match(p.name)))


def _marker_reason(sql: str) -> str | None:
    m = _MARKER.search(sql)
    return m.group(1).strip() if m else None


def _toggled_off(code: str) -> frozenset[str]:
    """The tables that this DO body turns RLS off for and on again."""
    seen: dict[str, set[str]] = {}
    for m in _RLS_TOGGLE.finditer(code):
        seen.setdefault(m.group(1).lower(), set()).add(m.group(2).upper())
    return frozenset(t for t, acts in seen.items() if acts == {"DISABLE", "ENABLE"})


def _unbound(sql: str, rls: frozenset[str], pick) -> list[str]:
    found = []
    for code, is_do in _units(sql):
        if is_do and _BIND.search(code):
            continue
        off = _toggled_off(code) if is_do else frozenset()
        found.extend(t for t in pick(code) if t in rls and t not in off)
    return found


def unbound_writes(sql: str, rls: frozenset[str]) -> list[str]:
    """The RLS tables that this migration writes at migration time with no
    tenant bound, in order, one entry per statement."""
    return _unbound(sql, rls, _writes)


def unbound_copies(sql: str, rls: frozenset[str]) -> list[str]:
    """The RLS tables that this migration reads into a copy at migration time
    with no tenant bound (task 5184)."""
    return _unbound(sql, rls, _copies)


def unbound_joins(sql: str, rls: frozenset[str]) -> list[str]:
    """The RLS tables that an UPDATE, DELETE or MERGE reads beside its target
    at migration time with no tenant bound (task 5185)."""
    return _unbound(sql, rls, _joins)


def unbound_inserts(sql: str, rls: frozenset[str]) -> list[str]:
    """The RLS tables that an INSERT ... SELECT writes into at migration time
    with no tenant bound (task 5207). The source may be exempt, as org_role is."""
    return _unbound(sql, rls, _inserts)


@functools.cache
def _scan_inserts() -> dict[str, list[str]]:
    rls = _rls_tables()
    out: dict[str, list[str]] = {}
    for path in _migrations():
        sql = path.read_text(encoding="utf-8-sig")
        if _marker_reason(sql) is not None:
            continue
        hits = unbound_inserts(sql, rls)
        if hits:
            out[path.name] = hits
    return out


@functools.cache
def _scan_joins() -> dict[str, list[str]]:
    rls = _rls_tables()
    out: dict[str, list[str]] = {}
    for path in _migrations():
        sql = path.read_text(encoding="utf-8-sig")
        if _marker_reason(sql) is not None:
            continue
        hits = unbound_joins(sql, rls)
        if hits:
            out[path.name] = hits
    return out


@functools.cache
def _scan_copies() -> dict[str, list[str]]:
    rls = _rls_tables()
    out: dict[str, list[str]] = {}
    for path in _migrations():
        sql = path.read_text(encoding="utf-8-sig")
        if _marker_reason(sql) is not None:
            continue
        hits = unbound_copies(sql, rls)
        if hits:
            out[path.name] = hits
    return out


@functools.cache
def _scan() -> dict[str, list[str]]:
    """{file name: the RLS tables it writes unbound} for each file with a hit
    and no marker."""
    rls = _rls_tables()
    out: dict[str, list[str]] = {}
    for path in _migrations():
        sql = path.read_text(encoding="utf-8-sig")
        if _marker_reason(sql) is not None:
            continue
        hits = unbound_writes(sql, rls)
        if hits:
            out[path.name] = hits
    return out


#: The files with an unbound backfill when the fence came (task 5167). They
#: ran on Metorite as a superuser, and on a fresh aroh database before the RLS
#: promotion. May only shrink: a new migration binds the tenant or carries the
#: marker with its reason.
_BEFORE_THE_FENCE: frozenset[str] = frozenset({
    "130_org_access_control.sql",
    "134_workflows_automation_health.sql",
    "137_quarantine_commingled_agent_data.sql",
    "139_room_authorship_and_agents.sql",
    "148_people_key_shape.sql",
    "156_projects_tags.sql",
    "158_per_org_credentials.sql",
    "161_projects_tenancy.sql",
    "163_crm_auto_lead_cursor.sql",
    "164_projects_intake.sql",
    "167_projects_seed_status_colours.sql",
    "168_projects_delta_sync.sql",
    "171_projects_run_state.sql",
    "184_rbac_user_identity_rekey_expand.sql",
    "196_projects_status_sets.sql",
    "197_projects_status_sets_tighten.sql",
    "207_every_app_by_default.sql",
    "209_people_email_unique_per_tenant.sql",
    "216_pm_tasks_estimate_backfill.sql",
    "217_gtd_task_store_drop.sql",
    "218_pm_tasks_shared_matrix.sql",
    "223_email_accounts_unique_per_tenant.sql",
    "227_email_mailbox_color_slot.sql",
    "234_org_settings_per_org.sql",
    "239_user_settings_per_org.sql",
    "288_crm_lead_status_probability.sql",
    "289_agent_run_exclusive_claim.sql",
})


#: The files with an unbound INSERT ... SELECT or CREATE TABLE AS from an RLS
#: table when the read check came (task 5184). May only shrink.
_READS_BEFORE_THE_FENCE: frozenset[str] = frozenset({
    "130_org_access_control.sql",
    "138_groups_and_session_participants.sql",
    "139_room_authorship_and_agents.sql",
    "156_projects_tags.sql",
    "159_control_plane.sql",
    "165_projects_watchers.sql",
    "182_identity_membership_catchup.sql",
    "289_agent_run_exclusive_claim.sql",
})


#: The files whose UPDATE, DELETE or MERGE read an RLS table beside the target
#: with no tenant bound when the join check came (task 5185). May only shrink.
_JOINS_BEFORE_THE_FENCE: frozenset[str] = frozenset({
    "139_room_authorship_and_agents.sql",
    "156_projects_tags.sql",
    "164_projects_intake.sql",
    "183_org_membership_status_reconcile.sql",
    "184_rbac_user_identity_rekey_expand.sql",
    "209_people_email_unique_per_tenant.sql",
    "216_pm_tasks_estimate_backfill.sql",
    "217_gtd_task_store_drop.sql",
    "218_pm_tasks_shared_matrix.sql",
    "223_email_accounts_unique_per_tenant.sql",
})


#: The files with an unbound INSERT ... SELECT into an RLS table when the seed
#: check came (task 5207). May only shrink.
_INSERTS_BEFORE_THE_FENCE: frozenset[str] = frozenset({
    "130_org_access_control.sql",
    "131_integration_memory_permissions.sql",
    "138_groups_and_session_participants.sql",
    "139_room_authorship_and_agents.sql",
    # org_group got RLS in 734, after 141 runs on every ladder.
    "141_seed_center_groups.sql",
    "156_projects_tags.sql",
    "165_projects_watchers.sql",
    "196_projects_status_sets.sql",
    "207_every_app_by_default.sql",
    "272_knowledge_pages.sql",
    "289_agent_run_exclusive_claim.sql",
    "296_email_shared_mailbox.sql",
})

_PER_ORG_LOOP = """
  DO $$ DECLARE o uuid; BEGIN FOR o IN SELECT id FROM organization LOOP
    PERFORM set_config('app.tenant_id', o::text, true);
    INSERT INTO ... SELECT ... WHERE organization_id = o;
  END LOOP;
  PERFORM set_config('app.tenant_id', '', true);  -- the last org must not stay bound
  END $$;"""


def test_the_scan_reads_the_tree() -> None:
    assert len(_migrations()) > 300, "the scan found too few migrations"
    rls = _rls_tables()
    assert {"email_accounts", "pm_projects", "crm_leads"} <= rls, "the RLS table list is wrong"
    assert "organization" not in rls


def test_no_new_migration_backfills_an_rls_table_unbound() -> None:
    new = {f: t for f, t in _scan().items() if f not in _BEFORE_THE_FENCE}
    assert new == {}, (
        "these migrations UPDATE or DELETE rows of an RLS table at migration time "
        "with no tenant bound. On Cloud SQL the owner is bound by RLS, so the "
        "statement touches 0 rows. Loop over organization with "
        "set_config('app.tenant_id', org::text, true) inside a DO block (see 221 "
        f"and 297), or add '-- rls-backfill-ok: <reason>': {new}")


def test_the_list_before_the_fence_has_no_stale_entry() -> None:
    stale = sorted(_BEFORE_THE_FENCE - set(_scan()))
    assert stale == [], f"remove these from _BEFORE_THE_FENCE, they bind now or are gone: {stale}"


def test_no_new_migration_copies_from_an_rls_table_unbound() -> None:
    new = {f: t for f, t in _scan_copies().items() if f not in _READS_BEFORE_THE_FENCE}
    assert new == {}, (
        "these migrations copy rows out of an RLS table (INSERT ... SELECT or "
        "CREATE TABLE AS) at migration time with no tenant bound. On Cloud SQL "
        "the owner is bound by RLS, so the copy reads 0 rows. Loop over "
        "organization with set_config('app.tenant_id', org::text, true) inside a "
        f"DO block, or add '-- rls-backfill-ok: <reason>': {new}")


def test_the_read_list_before_the_fence_has_no_stale_entry() -> None:
    stale = sorted(_READS_BEFORE_THE_FENCE - set(_scan_copies()))
    assert stale == [], f"remove these from _READS_BEFORE_THE_FENCE: {stale}"


def test_no_new_migration_joins_an_rls_table_unbound() -> None:
    new = {f: t for f, t in _scan_joins().items() if f not in _JOINS_BEFORE_THE_FENCE}
    assert new == {}, (
        "these migrations run an UPDATE ... FROM, a DELETE ... USING or a MERGE "
        "that reads an RLS table at migration time with no tenant bound. On Cloud "
        "SQL the owner is bound by RLS, so the join finds 0 rows. Bind the tenant "
        "in a DO loop, turn RLS off and on for that table, or add "
        f"'-- rls-backfill-ok: <reason>': {new}")


def test_the_join_list_before_the_fence_has_no_stale_entry() -> None:
    stale = sorted(_JOINS_BEFORE_THE_FENCE - set(_scan_joins()))
    assert stale == [], f"remove these from _JOINS_BEFORE_THE_FENCE: {stale}"


def test_no_new_migration_seeds_an_rls_table_unbound() -> None:
    new = {f: t for f, t in _scan_inserts().items() if f not in _INSERTS_BEFORE_THE_FENCE}
    assert new == {}, (
        "these migrations run an INSERT ... SELECT into an RLS table at migration "
        "time with no tenant bound. On Cloud SQL the owner is bound by RLS, so the "
        "WITH CHECK refuses each row, and a '-- rls-backfill-ok' marker does not "
        "change that. Seed one org at a time in a per-org loop (owner 2026-12-05, "
        f"task 5207, answer a372dadf):{_PER_ORG_LOOP}\n{new}")


def test_the_insert_list_before_the_fence_has_no_stale_entry() -> None:
    stale = sorted(_INSERTS_BEFORE_THE_FENCE - set(_scan_inserts()))
    assert stale == [], f"remove these from _INSERTS_BEFORE_THE_FENCE, they bind now or are gone: {stale}"


def test_each_marker_gives_a_reason() -> None:
    bare = [p.name for p in _migrations()
            if (why := _marker_reason(p.read_text(encoding="utf-8-sig"))) is not None
            and len(why.split()) < 4]
    assert bare == [], f"give each rls-backfill-ok marker a reason of a few words: {bare}"


# ── The parser itself, on small cases ──────────────────────────────────────

_RLS = frozenset({"email_accounts", "pm_tasks"})


def test_227_shape_is_caught() -> None:
    sql = (_MIGRATIONS / "227_email_mailbox_color_slot.sql").read_text(encoding="utf-8")
    assert unbound_writes(sql, _rls_tables()) == ["email_accounts"]


def test_a_bound_do_loop_passes() -> None:
    sql = """
    DO $$
    DECLARE org uuid;
    BEGIN
      FOR org IN SELECT id FROM organization LOOP
        PERFORM set_config('app.tenant_id', org::text, true);
        UPDATE pm_tasks SET x = 1 WHERE x IS NULL;
      END LOOP;
    END $$;
    """
    assert unbound_writes(sql, _RLS) == []


def test_an_unbound_do_block_is_caught() -> None:
    sql = "DO $b$ BEGIN DELETE FROM pm_tasks WHERE x IS NULL; END $b$;"
    assert unbound_writes(sql, _RLS) == ["pm_tasks"]


def test_a_function_body_is_skipped() -> None:
    sql = """
    CREATE OR REPLACE FUNCTION f() RETURNS void LANGUAGE sql AS $fn$
      UPDATE pm_tasks SET x = 1;
    $fn$;
    """
    assert unbound_writes(sql, _RLS) == []


def test_trigger_lock_and_grant_words_are_not_writes() -> None:
    sql = """
    CREATE TRIGGER t BEFORE UPDATE ON pm_tasks FOR EACH ROW EXECUTE FUNCTION g();
    ALTER TABLE x ADD FOREIGN KEY (a) REFERENCES pm_tasks(id) ON DELETE CASCADE ON UPDATE CASCADE;
    SELECT 1 FROM pm_tasks FOR UPDATE;
    GRANT SELECT, UPDATE ON pm_tasks TO acb_app;
    """
    assert unbound_writes(sql, _RLS) == []


def test_a_comment_is_not_a_write() -> None:
    sql = "-- UPDATE pm_tasks SET x = 1;\n/* DELETE FROM pm_tasks; */ SELECT 1;"
    assert unbound_writes(sql, _RLS) == []


def test_a_marker_inside_a_string_does_not_count() -> None:
    sql = "INSERT INTO t VALUES ('-- rls-backfill-ok: some reason here ok');"
    assert _marker_reason(sql) is None
    assert _marker_reason("-- rls-backfill-ok: the table is created empty here\n") is not None


def test_a_table_without_rls_is_not_counted() -> None:
    assert unbound_writes("UPDATE organization SET name = 'x';", _RLS) == []


def test_an_unbound_insert_select_is_caught() -> None:
    sql = "INSERT INTO archive (id) SELECT t.id FROM pm_tasks t JOIN email_accounts e ON true;"
    assert unbound_copies(sql, _RLS) == ["pm_tasks", "email_accounts"]


def test_a_cte_insert_and_create_table_as_are_caught() -> None:
    assert unbound_copies("WITH x AS (SELECT 1) INSERT INTO a SELECT * FROM pm_tasks;", _RLS) == ["pm_tasks"]
    assert unbound_copies("CREATE TABLE a AS SELECT * FROM public.pm_tasks;", _RLS) == ["pm_tasks"]


def test_a_bound_copy_and_a_plain_insert_pass() -> None:
    bound = """DO $$ DECLARE org uuid; BEGIN FOR org IN SELECT id FROM organization LOOP
      PERFORM set_config('app.tenant_id', org::text, true);
      INSERT INTO a SELECT id FROM pm_tasks; END LOOP; END $$;"""
    assert unbound_copies(bound, _RLS) == []
    assert unbound_copies("INSERT INTO pm_tasks (x) VALUES (1);", _RLS) == []
    assert unbound_copies("INSERT INTO a SELECT id FROM organization;", _RLS) == []
    assert unbound_copies("SELECT * FROM pm_tasks;", _RLS) == []


def test_a_copy_inside_an_if_branch_is_caught() -> None:
    sql = "DO $$ BEGIN IF true THEN INSERT INTO a SELECT id FROM pm_tasks; END IF; END $$;"
    assert unbound_copies(sql, _RLS) == ["pm_tasks"]


def test_a_comma_join_and_a_matview_are_caught() -> None:
    assert unbound_copies("INSERT INTO a SELECT 1 FROM organization o, pm_tasks t;", _RLS) == ["pm_tasks"]
    assert unbound_copies("CREATE MATERIALIZED VIEW v AS SELECT * FROM pm_tasks;", _RLS) == ["pm_tasks"]


def test_the_disable_way_out_needs_the_same_table_and_a_restore() -> None:
    other = """DO $$ BEGIN ALTER TABLE organization DISABLE ROW LEVEL SECURITY;
      UPDATE pm_tasks SET x = 1; ALTER TABLE organization ENABLE ROW LEVEL SECURITY; END $$;"""
    assert unbound_writes(other, _RLS) == ["pm_tasks"]
    no_restore = "DO $$ BEGIN ALTER TABLE pm_tasks DISABLE ROW LEVEL SECURITY; UPDATE pm_tasks SET x = 1; END $$;"
    assert unbound_writes(no_restore, _RLS) == ["pm_tasks"]
    text = "DO $$ BEGIN RAISE NOTICE 'DISABLE ROW LEVEL SECURITY'; UPDATE pm_tasks SET x = 1; END $$;"
    assert unbound_writes(text, _RLS) == ["pm_tasks"]


def test_a_do_block_that_turns_rls_off_passes() -> None:
    sql = """DO $$ BEGIN ALTER TABLE pm_tasks DISABLE ROW LEVEL SECURITY;
      INSERT INTO a SELECT id FROM pm_tasks;
      ALTER TABLE pm_tasks ENABLE ROW LEVEL SECURITY; END $$;"""
    assert unbound_copies(sql, _RLS) == []


def test_an_update_from_an_rls_table_is_caught() -> None:
    sql = "UPDATE org_membership m SET status = u.status FROM pm_tasks u WHERE u.id = m.id;"
    assert unbound_joins(sql, _RLS) == ["pm_tasks"]
    assert unbound_writes(sql, _RLS) == []


def test_delete_using_and_a_subquery_are_caught() -> None:
    assert unbound_joins("DELETE FROM a USING pm_tasks t WHERE t.id = a.id;", _RLS) == ["pm_tasks"]
    sql = "UPDATE a SET x = 1 WHERE id IN (SELECT id FROM email_accounts);"
    assert unbound_joins(sql, _RLS) == ["email_accounts"]


def test_a_self_update_and_a_plain_join_are_not_joins() -> None:
    assert unbound_joins("UPDATE pm_tasks t SET x = 1 FROM pm_tasks p WHERE p.id = t.id;", _RLS) == []
    assert unbound_joins("UPDATE a SET x = 1 FROM organization o WHERE o.id = a.org;", _RLS) == []
    bound = """DO $$ DECLARE org uuid; BEGIN FOR org IN SELECT id FROM organization LOOP
      PERFORM set_config('app.tenant_id', org::text, true);
      UPDATE a SET x = 1 FROM pm_tasks t WHERE t.id = a.id; END LOOP; END $$;"""
    assert unbound_joins(bound, _RLS) == []


def test_on_conflict_do_update_is_not_a_join() -> None:
    sql = "INSERT INTO a (id) VALUES (1) ON CONFLICT (id) DO UPDATE SET x = 1;"
    assert unbound_joins(sql, _RLS) == []
    assert unbound_writes(sql, _RLS) == []


def test_an_unbound_seed_into_an_rls_table_is_caught() -> None:
    sql = "INSERT INTO pm_tasks (role_id, x) SELECT r.id, 'p' FROM org_role r ON CONFLICT DO NOTHING;"
    assert unbound_inserts(sql, _RLS) == ["pm_tasks"]
    assert unbound_copies(sql, _RLS) == []
    assert unbound_inserts("DO $$ BEGIN INSERT INTO pm_tasks SELECT 1; END $$;", _RLS) == ["pm_tasks"]


def test_a_seed_in_a_bound_per_org_loop_passes() -> None:
    sql = """DO $$ DECLARE o uuid; BEGIN FOR o IN SELECT id FROM organization LOOP
      PERFORM set_config('app.tenant_id', o::text, true);
      INSERT INTO pm_tasks (role_id, x) SELECT r.id, 'p' FROM org_role r
       WHERE r.organization_id = o; END LOOP; END $$;"""
    assert unbound_inserts(sql, _RLS) == []


def test_a_seed_into_an_exempt_table_and_a_values_row_pass() -> None:
    assert unbound_inserts("INSERT INTO org_role (id) SELECT id FROM organization;", _RLS) == []
    assert unbound_inserts("INSERT INTO pm_tasks (x) VALUES (1) ON CONFLICT DO NOTHING;", _RLS) == []
    assert unbound_inserts("INSERT INTO pm_tasks VALUES ((SELECT 1));", _RLS) == []


def test_a_cte_seed_into_an_rls_table_is_caught() -> None:
    sql = "WITH r AS (SELECT id FROM org_role) INSERT INTO public.pm_tasks (x) SELECT id FROM r;"
    assert unbound_inserts(sql, _RLS) == ["pm_tasks"]
    assert unbound_inserts("INSERT INTO pm_tasks (x) (SELECT 1);", _RLS) == ["pm_tasks"]
