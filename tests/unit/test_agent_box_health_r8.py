"""WS-MCP SW-77a — the box heartbeat, the write of the machine record (R8).

Spec: ``project-docs/specs/agent_coordination.md`` SW-77a, and
``project-docs/specs/external_agent_access.md`` §10.9 (box tokens).

**Hermetic half** (no database). The migration is found by CONTENT (R1), is
expand only (R6) and has the house shape of R5. The one-channel rule is a
structural scan. The ONE ``agent_oauth.effective_scopes`` counts
``box:runner`` only for a box token, and the scope stands alone. Consent, the
token answer and the read-only door never grant it. The mint refuses it with
another scope. The body rules refuse each untrusted value.

**R8 half.** The edge calls the REAL gateway app through
``httpx.ASGITransport``. Branch 0, the real router and the real
``agent_connection`` rows run on a private, phase-4-promoted catalog, as a
NON-privileged role (no superuser, no BYPASSRLS), with two organizations.
Branch 0 keeps its nonces and its write cap in a fake under the REAL
``TenantRedis``, so the run needs no Redis.

The "Done when" items of SW-77a, each with its tests:

1. A box token with ``box:runner`` writes one row, and a second report
   updates that row (``TestTheBoxWrites``).
2. An OAuth connection gets 403 ``box_only``, not 401, and so does a box
   token with only ``projects:*`` (``TestWhoMayNotWrite``).
3. A revoked or expired token gets 401 and writes nothing. With the flag off
   the route answers 404 and the tool is not listed (``TestWhoMayNotWrite``,
   ``TestTheFlag``).
4. Org A writes only an org A row, and org B's tenant reads 0 rows of org A.
   A body ``organization_id`` or ``connection_id`` gets 422
   (``TestTheTenant``).
5. A mint of ``box:runner`` with another scope gets 422 ``box_runner_alone``
   (``test_the_mint_keeps_the_runner_scope_alone``).
6. Each untrusted value outside its rule gets 422 (``TestUntrustedValues``).
7. The migration is expand only, found by content (``test_the_migration_*``).
8. The one-channel scan (``test_one_channel_writes_the_machine_record``).

Mutations (R7), each turns the named test red. ``D`` is
``packages/acb_auth/acb_auth/deps.py``, ``O`` is
``packages/acb_auth/acb_auth/agent_oauth.py``, ``M`` is the migration.

* M1. ``D`` ``_claim_call``: drop the credential check of the box pair.
  ``test_an_oauth_connection_with_projects_write_gets_403``.
* M2. ``M``: drop the ``FORCE  ROW LEVEL SECURITY`` line.
  ``test_the_migration_has_the_house_shape``.
* M3. ``O`` ``parse_scope``: let ``box:runner`` through.
  ``test_consent_and_the_token_answer_never_grant_the_runner_scope`` and
  ``test_mcp_edge_coverage.py::test_the_box_runner_scope_covers_only_its_named_pairs``.

The "Done when" items of SW-77b (the read and "offline"), each with its
tests:

9. A member reads the boxes of the member's own connections only
   (``TestTheRead.test_a_member_reads_only_own_boxes``).
10. A holder of ``data:org:read`` reads every box of the org
    (``test_the_holder_of_org_read_reads_every_box_of_the_org``).
11. Org B's boxes never show, in either case (the two tests above, and
    ``test_org_b_reads_only_its_own_box``).
12. A fixed clock cuts "offline" at 3 minutes: false at 179 s, true at 181 s
    (``TestOffline``).
13. With the flag off, the read answers 404 and the tool is not listed. A
    runner token gets 403 (``TestTheReadGates``).

Mutations of SW-77b (R7). ``B`` is ``gateway/routes/box_health.py``.

* M4. ``B`` ``_MACHINES_SQL``: drop the member filter (``OR member_email =
  :member`` reads ``OR true``). ``test_a_member_reads_only_own_boxes``.
* M5. ``B`` ``_MACHINES_SQL``: drop the offline cut (``offline`` reads
  ``false``). ``test_a_fixed_clock_cuts_offline_at_three_minutes``.

The "Done when" items of MCAP-1 (``agent_coordination.md`` §3.12.19, task
4489), each with its tests:

14. The ten columns exist, in one expand-only migration found by content,
    that runs twice (``test_the_capacity_migration_*``,
    ``TestTheCapacityFields.test_the_migration_runs_twice``).
15. The write accepts each field and null, and refuses each value outside its
    rule (``BAD_BODIES``, ``TestTheCapacityFields``).
16. The read returns each field, through the route and the edge
    (``TestTheCapacityFields.test_the_write_and_the_read_carry_the_fields``).
17. Org B's capacity never shows in org A
    (``TestTheCapacityFields.test_org_b_capacity_never_shows_in_org_a``).

Mutations of MCAP-1 (R7). ``B`` is ``gateway/routes/box_health.py``.

* M6. ``B`` ``_UPSERT_SQL``: drop ``cpu_pct = EXCLUDED.cpu_pct`` from ``DO
  UPDATE SET``. ``test_a_second_report_replaces_each_field``.
* M7. ``B`` ``BoxHealthIn``: drop ``cpu_pct`` from ``_NUMBER_FIELDS``.
  ``test_the_body_refuses_each_untrusted_value`` (``{"cpu_pct": True}``).

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_box_health_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import access as access_module
from acb_auth import agent_oauth, agent_signing, agent_tokens
from acb_auth.access import invalidate as invalidate_access
from acb_common import get_settings, tenant_redis
from acb_common.tenant_redis import TenantRedis
from agent_edge import app as edge_app_module
from agent_edge import gateway_client, tools
from fastapi import HTTPException
from gateway.routes import box_health
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import test_mcp_edge_writes as w
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database
from tests.unit.test_mcp_edge_task_writes import _FakeRedis
from tests.unit._warm_gateway import warm

_REPO = Path(__file__).resolve().parents[2]
_MIGRATIONS = _REPO / "infra" / "postgres"

ISSUER = w.ISSUER
RESOURCE = w.RESOURCE
KEY = "mcp-box-health-signing-key-" + "b" * 24
INTERNAL = "mcp-box-health-internal-token"
OAUTH_ORIGIN = "https://client.example"
OAUTH_CLIENT = "https://client.example/meta.json"
DOMAIN = "boxhealth.test"
OWNER_A = f"owner-a@{DOMAIN}"
MEMBER_B = f"member-b@{DOMAIN}"
#: SW-77b. A second member of org A, and a holder of ``data:org:read``.
MEMBER_A2 = f"member-a2@{DOMAIN}"
ADMIN_A = f"admin-a@{DOMAIN}"
MACHINES = agent_oauth.BOX_MACHINES_ROUTE
RUNNER = agent_oauth.BOX_RUNNER

_APP_ROLE = "acb_app_boxhealth"
_APP_PW = "boxhealth_scratch_pw"

_DB_GATE = w._DB_GATE


# ── Hermetic: the migration (R1, R5, R6) ────────────────────────────────────


def _migration_path() -> Path:
    """The migration that creates the table, found by CONTENT (R1)."""
    found = [
        p for p in sorted(_MIGRATIONS.glob("[0-9]*_*.sql"))
        if "CREATE TABLE IF NOT EXISTS agent_box_health" in p.read_text(encoding="utf-8")
    ]
    assert len(found) == 1, [p.name for p in found]
    return found[0]


def _sql_only(sql: str) -> str:
    """*sql* with each ``--`` comment line taken out."""
    return "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))


def test_the_migration_has_the_house_shape() -> None:
    """R5: a tenant column with ENABLE and FORCE RLS and one policy with USING
    and WITH CHECK. One row for each box, a cascade from the connection."""
    sql = _sql_only(_migration_path().read_text(encoding="utf-8"))
    assert "'ALTER TABLE %I ENABLE ROW LEVEL SECURITY'" in sql
    assert "'ALTER TABLE %I FORCE  ROW LEVEL SECURITY'" in sql
    assert "ARRAY['agent_box_health']" in sql
    assert re.search(r"REFERENCES organization \(id\) ON DELETE CASCADE\s+DEFAULT", sql)
    assert "PRIMARY KEY (organization_id, connection_id)" in sql
    assert re.search(r"REFERENCES agent_connection \(id\) ON DELETE CASCADE", sql)
    assert "'USING      (organization_id = current_setting(''app.tenant_id'', true)::uuid) '" in sql
    assert "WITH CHECK (organization_id = current_setting(''app.tenant_id'', true)::uuid)" in sql
    assert "GRANT" not in sql
    for column in ("member_email", "reported_at", "mem_free_mb", "disk_free_mb", "load_1m",
                   "sessions", "sign_in_state", "account_state", "quota_state",
                   "account_note", "ci_lane_busy", "leases", "idle_counts"):
        assert re.search(rf"^\s+{column}\s", sql, re.MULTILINE), column


def test_the_migration_is_expand_only() -> None:
    """R6: CREATE ... IF NOT EXISTS, and no ALTER or DROP of a table that
    exists. The only ALTER is the RLS of the new table, inside its guard."""
    sql = _sql_only(_migration_path().read_text(encoding="utf-8"))
    assert re.findall(r"CREATE TABLE (?!IF NOT EXISTS)", sql) == []
    assert re.findall(r"CREATE (?:UNIQUE )?INDEX (?!IF NOT EXISTS)", sql) == []
    for word in ("DROP TABLE", "DROP COLUMN", "RENAME", "TRUNCATE", "DELETE FROM",
                 "UPDATE ", "ALTER COLUMN"):
        assert word not in sql.upper(), word
    named = re.findall(r"ALTER TABLE\s+(?!%I)(\w+)", sql)
    assert named == [], named
    assert sql.count("CREATE TABLE IF NOT EXISTS") == 1


def test_the_checks_hold_the_same_lists_as_the_one_copy() -> None:
    """The CHECKs of the migration name the closed lists and keys of
    ``agent_oauth`` (``BOX_*``), so the two halves cannot drift."""
    sql = _migration_path().read_text(encoding="utf-8")

    def listed(values: tuple[str, ...]) -> str:
        return ", ".join(f"'{v}'" for v in values)
    assert f"sign_in_state IN ({listed(agent_oauth.BOX_SIGN_IN_STATES)})" in sql
    assert f"account_state IN ({listed(agent_oauth.BOX_ACCOUNT_STATES)})" in sql
    assert f"quota_state IN ({listed(agent_oauth.BOX_QUOTA_STATES)})" in sql
    assert f"ARRAY[{listed(agent_oauth.BOX_IDLE_KEYS)}]" in sql
    assert f"BETWEEN 0 AND {agent_oauth.BOX_MB_MAX}" in sql
    assert f"load_1m BETWEEN 0 AND {agent_oauth.BOX_LOAD_MAX}" in sql
    assert f"sessions BETWEEN 0 AND {agent_oauth.BOX_SESSIONS_MAX}" in sql
    assert f"char_length(account_note) <= {agent_oauth.BOX_NOTE_MAX}" in sql


# ── Hermetic: the MCAP-1 migration (R1, R6) ─────────────────────────────────

#: The phrase that finds the MCAP-1 migration by content (R1).
_CAPACITY_MARK = "ADD COLUMN IF NOT EXISTS mem_total_mb"
#: The control-character class of the note CHECK of 539. Postgres text
#: cannot hold ``\x00``, so the SQL class starts at ``\x01``.
_SQL_CONTROL = r"'[\x01-\x1f\x7f-\x9f]'"


def _capacity_migration_path() -> Path:
    """The migration that adds the capacity fields, found by CONTENT (R1)."""
    found = [
        p for p in sorted(_MIGRATIONS.glob("[0-9]*_*.sql"))
        if _CAPACITY_MARK in p.read_text(encoding="utf-8")
    ]
    assert len(found) == 1, [p.name for p in found]
    return found[0]


#: LIMIT-1b. The phrase that finds the limits migration by content (R1).
_LIMITS_MARK = "ADD COLUMN IF NOT EXISTS limits_notified"


def _limits_migration_path() -> Path:
    """The migration that adds the limit columns, found by CONTENT (R1)."""
    found = [
        p for p in sorted(_MIGRATIONS.glob("[0-9]*_*.sql"))
        if _LIMITS_MARK in p.read_text(encoding="utf-8")
    ]
    assert len(found) == 1, [p.name for p in found]
    return found[0]


#: FLEET-3 (task 5083). The migration that raises the bound of ``limits`` to
#: 3 items, for the kind ``signed_out``. Found by CONTENT (R1).
_LIMITS_THREE_MARK = "DROP CONSTRAINT IF EXISTS agent_box_health_limits"


def _limits_three_migration_path() -> Path:
    """The FLEET-3 migration, found by CONTENT (R1)."""
    found = [
        p for p in sorted(_MIGRATIONS.glob("[0-9]*_*.sql"))
        if _LIMITS_THREE_MARK in p.read_text(encoding="utf-8")
    ]
    assert len(found) == 1, [p.name for p in found]
    return found[0]


def _foreman_migration_path() -> Path:
    """The FORGE-4a migration, found by CONTENT (R1)."""
    found = [
        p for p in sorted(_MIGRATIONS.glob("[0-9]*_*.sql"))
        if "ADD COLUMN IF NOT EXISTS foreman_seen_at" in p.read_text(encoding="utf-8")
    ]
    assert len(found) == 1, [p.name for p in found]
    return found[0]


def _cli_order_migration_path() -> Path:
    """The CLI-3b migration, found by CONTENT (R1)."""
    found = [
        p for p in sorted(_MIGRATIONS.glob("[0-9]*_*.sql"))
        if "ADD COLUMN IF NOT EXISTS cli_order_id" in p.read_text(encoding="utf-8")
    ]
    assert len(found) == 1, [p.name for p in found]
    return found[0]


def test_the_capacity_migration_adds_the_ten_columns() -> None:
    """MCAP-1: each field of ``agent_oauth.BOX_CAPACITY_KEYS`` is one nullable
    column, with no default and no backfill."""
    sql = _sql_only(_capacity_migration_path().read_text(encoding="utf-8"))
    added = re.findall(r"ADD COLUMN IF NOT EXISTS (\w+)\s+([A-Z]+(?:\(\d+, \d+\))?)[,;]?$",
                       sql, re.MULTILINE)
    assert [name for name, _ in added] == list(agent_oauth.BOX_CAPACITY_KEYS)
    types = dict(added)
    for name in ("cpu_pct", "cpu_pct_peak_15m", "disk_busy_pct"):
        assert types[name] == "NUMERIC(5, 2)", name
    for name in ("os", "host_label", "reporter_version"):
        assert types[name] == "TEXT", name
    assert len(agent_oauth.BOX_CAPACITY_KEYS) == 10


def test_the_capacity_migration_is_expand_only() -> None:
    """R6: ADD COLUMN IF NOT EXISTS only, no default, no NOT NULL, no
    backfill. Each CHECK goes in NOT VALID inside a guard, then VALIDATE."""
    sql = _sql_only(_capacity_migration_path().read_text(encoding="utf-8"))
    upper = sql.upper()
    for word in ("DROP ", "RENAME", "TRUNCATE", "DELETE FROM", "UPDATE ", "ALTER COLUMN",
                 "CREATE TABLE", "NOT NULL", "DEFAULT", "INSERT ", "POLICY", "GRANT",
                 "ROW LEVEL SECURITY"):
        assert word not in upper, word
    assert re.findall(r"ADD COLUMN (?!IF NOT EXISTS)", sql) == []
    assert re.findall(r"ALTER TABLE\s+(\w+)", sql) == ["agent_box_health"] * 7
    constraints = re.findall(r"ADD CONSTRAINT (\w+) CHECK", sql)
    assert constraints == ["agent_box_health_capacity", "agent_box_health_os",
                           "agent_box_health_labels"]
    assert sql.count(") NOT VALID;") == 3
    for name in constraints:
        assert f"AND conname = '{name}'" in sql, name
        assert f"VALIDATE CONSTRAINT {name};" in sql, name
    assert "SET LOCAL lock_timeout" in sql


def test_the_capacity_checks_hold_the_same_rules_as_the_one_copy() -> None:
    """The CHECKs name the bounds, the OS list and the text rule of
    ``agent_oauth`` (``BOX_*``), so the two halves cannot drift."""
    sql = _capacity_migration_path().read_text(encoding="utf-8")
    words = ", ".join(f"'{v}'" for v in agent_oauth.BOX_OS_WORDS)
    assert f"os IN ({words})" in sql
    mb = agent_oauth.BOX_MB_MAX
    for name in ("mem_total_mb", "mem_free_min_15m_mb", "disk_total_mb"):
        assert f"{name} BETWEEN 0 AND {mb}" in sql, name
    assert (f"cpu_count BETWEEN {agent_oauth.BOX_CPU_COUNT_MIN} AND "
            f"{agent_oauth.BOX_CPU_COUNT_MAX}") in sql
    for name in ("cpu_pct", "cpu_pct_peak_15m", "disk_busy_pct"):
        assert f"{name} BETWEEN 0 AND {agent_oauth.BOX_PCT_MAX}" in sql, name
    assert f"char_length(host_label) BETWEEN 1 AND {agent_oauth.BOX_HOST_LABEL_MAX}" in sql
    assert (f"char_length(reporter_version) BETWEEN 1 AND "
            f"{agent_oauth.BOX_REPORTER_VERSION_MAX}") in sql
    assert f"account_note !~ {_SQL_CONTROL}" in _migration_path().read_text(encoding="utf-8")


def test_the_label_check_holds_the_cc_and_cf_rule_of_agent_oauth() -> None:
    """MCAP-1 fix round 2: the CHECK of the label and the version refuses each
    control (Cc) and format (Cf) character, as ``agent_oauth.box_text_refused``
    does, over every code point. Postgres and Python read the escapes
    ``\\xhh``, ``\\uhhhh`` and ``\\Uhhhhhhhh`` the same way. The class is ASCII
    text, so the file holds no raw bidi character. NUL stays out, because a
    text value cannot hold it."""

    sql = _capacity_migration_path().read_text(encoding="utf-8")
    found = {
        column: re.findall(rf"{column} !~ '\[([^\]]*)\]'", sql)
        for column in ("host_label", "reporter_version")
    }
    assert [len(v) for v in found.values()] == [1, 1], found
    (cls,) = set(found["host_label"]) | set(found["reporter_version"])
    assert cls.isascii()
    # Fix round 3: Python reads exactly 2 hex digits after \\x, but Postgres
    # reads up to 255. A third hex digit would mean another character in
    # each reader, so the class holds none.
    assert re.findall(r"\\x[0-9a-fA-F]{3}", cls) == []
    assert re.findall(r"\\x[0-9a-fA-F]{2}", cls)
    refused = re.compile(f"[{cls}]")
    wrong = []
    for cp in range(1, 0x110000):
        if 0xD800 <= cp <= 0xDFFF:
            continue
        ch = chr(cp)
        if bool(refused.fullmatch(ch)) != agent_oauth.box_text_refused(ch):
            wrong.append(hex(cp))
    assert wrong == []


# ── Hermetic: one channel (R7) ──────────────────────────────────────────────

#: The trees that hold code. A doc may name the table. A test may name it.
_CODE_ROOTS = ("apps", "packages", "scripts", "workbench", "infra", "deploy", "skills")
_CODE_SUFFIXES = {".py", ".sql", ".ts", ".tsx", ".js", ".mjs", ".sh"}
#: The derived copies of the migration: the tenancy phases and the dump.
_DERIVED = (_REPO / "infra" / "postgres" / "generated",
            _REPO / "infra" / "postgres" / "schema.generated.sql")
#: Case-insensitive: Postgres folds an unquoted name to lower case, so
#: AGENT_BOX_HEALTH names the same table (review of 789c00085f).
_TABLE = re.compile(r"\bagent_box_health\b", re.IGNORECASE)


def test_one_channel_writes_the_machine_record() -> None:
    """SW-77a "One channel": the name ``agent_box_health`` appears in ONE
    writer module and in the migration, and in no other code. A second
    reader, writer or file read of the record fails here. SW-77b adds its
    read to the writer module or names its module here, in its own PR. MCAP-1
    adds its migration, found by content. Its reporter in ``scripts/`` never
    names the table (``test_machine_health_report.py`` holds the helpers)."""
    hits: set[str] = set()
    for root in _CODE_ROOTS:
        for path in (_REPO / root).rglob("*"):
            if path.suffix not in _CODE_SUFFIXES or not path.is_file():
                continue
            if "node_modules" in path.parts or ".next" in path.parts:
                continue
            if any(path == d or d in path.parents for d in _DERIVED):
                continue
            if _TABLE.search(path.read_text(encoding="utf-8", errors="replace")):
                hits.add(path.relative_to(_REPO).as_posix())
    assert hits == {
        "apps/services/gateway/gateway/routes/box_health.py",
        # The member purge deletes the member's rows (task 1923 fix, PR 3087).
        # It names the table in one delete clause, and it reads nothing.
        "apps/services/gateway/gateway/routes/admin/members.py",
        _migration_path().relative_to(_REPO).as_posix(),
        # MCAP-1 (task 4489): the capacity columns.
        _capacity_migration_path().relative_to(_REPO).as_posix(),
        # LIMIT-1b (task 4703, §3.12.20 rule 5): the one server match of a
        # run to the limit of its machine. It reads the record, and it writes
        # nothing. The write stays in box_health.py.
        "apps/services/gateway/gateway/routes/projects/limit_pause.py",
        # EA-20a (task 7332): the report of unused sign-ins. It asks only if a
        # box ever reported, it prints counts, and its transaction is READ ONLY.
        "scripts/agent_signin_report.py",
        _limits_migration_path().relative_to(_REPO).as_posix(),
        # FLEET-3 (task 5083): the CHECK of the limits takes 3 items. It
        # changes the CHECK only, and it reads and writes no row.
        _limits_three_migration_path().relative_to(_REPO).as_posix(),
        # FLEET-8 (task 5089): the two account columns and their CHECK. It
        # reads and writes no row.
        _accounts_migration_path().relative_to(_REPO).as_posix(),
        # FORGE-4a (task 5957): the four Foreman columns and their CHECKs. It
        # reads and writes no row.
        _foreman_migration_path().relative_to(_REPO).as_posix(),
        # CLI-3b (task 6654): the eight columns of "Update now" and their
        # CHECKs. It reads and writes no row.
        _cli_order_migration_path().relative_to(_REPO).as_posix(),
        # AROH-1e (task 4420): the NULLIF move of every tenant policy names the
        # table once in its ALTER POLICY list. It reads and writes no row.
        # Found by name, so a renumber at merge does not break this line.
        *(p.relative_to(_REPO).as_posix() for p in
          (_REPO / "infra" / "postgres").glob("*_tenant_policy_nullif.sql")),
    }, sorted(hits)


# ── Hermetic: the scope (Q18) ───────────────────────────────────────────────


def test_only_a_box_token_holds_the_runner_scope() -> None:
    """The ONE rule counts ``box:runner`` only for credential ``box``, only
    when the token and the connection both name it, and then alone."""
    box = agent_oauth.BOX_CREDENTIAL
    eff = agent_oauth.effective_scopes
    assert eff(RUNNER, [RUNNER], credential=box) == frozenset({RUNNER})
    assert eff(RUNNER, [RUNNER], credential="oauth") == frozenset()
    assert eff(RUNNER, [RUNNER]) == frozenset()
    assert eff(RUNNER, ["projects:read"], credential=box) == frozenset()
    assert eff("projects:read", [RUNNER, "projects:read"], credential=box) == frozenset(
        {"projects:read"})
    # It stands alone, even on a row that a hand edit widened.
    assert eff(f"projects:write {RUNNER}", ["projects:write", RUNNER],
               credential=box) == frozenset({RUNNER})
    # A malformed token scope gives no scope.
    assert eff(f'{RUNNER} "bad', [RUNNER], credential=box) == frozenset()
    assert eff("projects:write", ["projects:write", RUNNER], credential="oauth") == (
        frozenset({"projects:write", "projects:read"}))


def test_consent_and_the_token_answer_never_grant_the_runner_scope() -> None:
    """``/authorize`` and the consent page read ``parse_scope``, the token
    endpoint reads ``granted_scope``, ``approve`` mints ``mint_scope``, and
    the read-only door narrows with ``read_only``. None keeps the scope."""
    assert agent_oauth.parse_scope(RUNNER) == ()
    assert agent_oauth.parse_scope(f"projects:read {RUNNER}") == ("projects:read",)
    assert RUNNER not in agent_oauth.SUPPORTED_SCOPES
    assert RUNNER not in agent_oauth.advertised_scopes()
    assert agent_oauth.granted_scope(RUNNER, [RUNNER]) == ""
    assert agent_oauth.mint_scope([RUNNER, "projects:read"], [RUNNER]) == "projects:read"
    assert agent_oauth.read_only({RUNNER, "projects:read"}) == frozenset({"projects:read"})
    assert agent_tokens.ceiling_of([RUNNER], [RUNNER]) == ()
    assert agent_oauth.parse_box_scope(RUNNER) == (RUNNER,)
    assert agent_oauth.box_scope_string([RUNNER]) == RUNNER


def test_the_mint_keeps_the_runner_scope_alone() -> None:
    """Q18: the runner token is a second token with ``box:runner`` only. The
    gateway mint answers 422 ``box_runner_alone``, and the store refuses."""
    from gateway.routes import agent_access

    assert agent_tokens._box_scopes([RUNNER]) == (RUNNER,)
    with pytest.raises(ValueError):
        agent_tokens._box_scopes([RUNNER, "projects:read"])
    assert agent_access._box_scopes([RUNNER]) == (RUNNER,)
    for asked in (["projects:read box:runner"], [RUNNER, "projects:write"]):
        with pytest.raises(HTTPException) as refused:
            agent_access._box_scopes(asked)
        assert refused.value.status_code == 422
        assert refused.value.detail["error"] == agent_oauth.BOX_RUNNER_ALONE


def test_the_flag_is_per_org(monkeypatch: pytest.MonkeyPatch) -> None:
    org = str(uuid.uuid4())
    monkeypatch.setattr(get_settings(), "agent_box_health_orgs", "")
    assert not agent_oauth.box_health_allowed(org)
    monkeypatch.setattr(get_settings(), "agent_box_health_orgs", f"x, {org.upper()}")
    assert agent_oauth.box_health_allowed(org)
    assert not agent_oauth.box_health_allowed(str(uuid.uuid4()))
    monkeypatch.setattr(get_settings(), "agent_box_health_orgs", "*")
    assert agent_oauth.box_health_allowed(org)
    assert not agent_oauth.box_health_allowed(None)


# ── Hermetic: the untrusted values ──────────────────────────────────────────

#: Each body that the route must refuse with 422, and the reason.
BAD_BODIES: list[dict[str, Any]] = [
    {"mem_free_mb": -1}, {"mem_free_mb": agent_oauth.BOX_MB_MAX + 1},
    {"disk_free_mb": -1}, {"load_1m": agent_oauth.BOX_LOAD_MAX + 1}, {"load_1m": -0.5},
    {"load_1m": True}, {"load_1m": "1.0"}, {"sessions": agent_oauth.BOX_SESSIONS_MAX + 1},
    {"mem_free_mb": True}, {"mem_free_mb": 1.5}, {"sessions": "3"},
    {"sign_in_state": "admin"}, {"account_state": "paid"}, {"quota_state": "full"},
    {"account_note": "ok\x00"}, {"account_note": "ok\x1b[31m"}, {"account_note": "a\x85b"},
    {"account_note": "x" * (agent_oauth.BOX_NOTE_MAX + 1)}, {"ci_lane_busy": "yes"},
    {"leases": {"BAD KEY": 1}}, {"leases": {"port": -1}}, {"leases": {"port": "1"}},
    {"leases": {f"k{i}": 1 for i in range(agent_oauth.BOX_LEASE_KINDS_MAX + 1)}},
    {"idle_counts": {"S8": {"did": 1, "would": 1}}},
    {"idle_counts": {"S1": {"did": 1}}},
    {"idle_counts": {"S1": {"did": 1, "would": 1, "path": "/tmp/x"}}},
    {"idle_counts": {"S1": {"did": "1", "would": 1}}},
    {"idle_counts": {"S1": {"did": 1.5, "would": 1}}},
    {"idle_counts": {"S1": {"did": -1, "would": 1}}},
    {"idle_counts": {"S1": "1"}},
    {"idle_counts": {"S1": {"did": ["a"], "would": 1}}},
    {"organization_id": str(uuid.uuid4())}, {"connection_id": str(uuid.uuid4())},
    {"member_email": "x@y.test"}, {"reported_at": "2026-01-01T00:00:00Z"},
    # MCAP-1: the capacity fields.
    {"mem_total_mb": -1}, {"mem_total_mb": agent_oauth.BOX_MB_MAX + 1},
    {"mem_total_mb": True}, {"mem_total_mb": 1.5}, {"mem_free_min_15m_mb": -1},
    {"mem_free_min_15m_mb": "100"}, {"disk_total_mb": agent_oauth.BOX_MB_MAX + 1},
    {"cpu_count": 0}, {"cpu_count": agent_oauth.BOX_CPU_COUNT_MAX + 1}, {"cpu_count": "4"},
    {"cpu_pct": -0.1}, {"cpu_pct": agent_oauth.BOX_PCT_MAX + 0.5}, {"cpu_pct": True},
    {"cpu_pct": "50"}, {"cpu_pct_peak_15m": 101}, {"cpu_pct_peak_15m": False},
    {"disk_busy_pct": -1}, {"disk_busy_pct": "1"}, {"os": "plan9"}, {"os": "Linux"},
    {"os": 1}, {"host_label": ""}, {"host_label": "x" * (agent_oauth.BOX_HOST_LABEL_MAX + 1)},
    {"host_label": "VJ\nPC"}, {"host_label": "VJ\x00PC"}, {"host_label": "a\x85b"},
    {"host_label": 7}, {"reporter_version": ""},
    {"reporter_version": "1" * (agent_oauth.BOX_REPORTER_VERSION_MAX + 1)},
    {"reporter_version": "1.0\x1b[31m"},
    # MCAP-1 fix round: a format character (Cf) could spoof a label on the
    # map. These are in the Basic Multilingual Plane, so the edge pattern
    # refuses them first.
    {"host_label": "VJ\u202ePC"}, {"host_label": "\u200bVJ PC"}, {"host_label": "VJ\u00adPC"},
    {"host_label": "VJ\u2066PC\u2069"}, {"reporter_version": "1.0\ufeff"},
    {"reporter_version": "1.0\u200d"},
]

#: MCAP-1 fix round. Format characters above U+FFFF. The edge schema pattern
#: holds the Basic Multilingual Plane only, so the edge run and the route
#: refuse these.
ASTRAL_SPOOFS: list[str] = ["VJ\U000e0001PC", "VJ\U0001d173PC", "\U000110bdVJ"]

#: MCAP-1. One report of each capacity field, with values that a float of
#: REAL could not carry back as written.
CAPACITY: dict[str, Any] = {
    "mem_total_mb": 32768, "mem_free_min_15m_mb": 3900, "cpu_count": 16, "cpu_pct": 12.3,
    "cpu_pct_peak_15m": 87.65, "disk_total_mb": 953_869, "disk_busy_pct": 33.33,
    "os": "windows", "host_label": "VJ PC", "reporter_version": "1.0.0",
}
#: MCAP-1. A second report with other values for each field.
CAPACITY_2: dict[str, Any] = {
    "mem_total_mb": 16384, "mem_free_min_15m_mb": 100, "cpu_count": 8, "cpu_pct": 0.1,
    "cpu_pct_peak_15m": 100, "disk_total_mb": 1, "disk_busy_pct": 0,
    "os": "linux", "host_label": "metorite-home", "reporter_version": "1.0.1",
}

GOOD_BODY: dict[str, Any] = {
    "mem_free_mb": 4096, "disk_free_mb": 81920, "load_1m": 1.25, "sessions": 3,
    "sign_in_state": "signed_in", "account_state": "rate_limited",
    "quota_state": "near_limit", "account_note": "until 14:00", "ci_lane_busy": True,
    "leases": {"database": 2, "port": 1},
    "idle_counts": {"S1": {"did": 0, "would": 2}, "UNKNOWN": {"did": 0, "would": 1}},
}


@pytest.mark.parametrize("bad", BAD_BODIES)
def test_the_body_refuses_each_untrusted_value(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        box_health.BoxHealthIn.model_validate(bad)


def test_the_good_body_passes_and_idle_counts_are_counts_only() -> None:
    """The R7 fence of "counts only": each leaf of ``idle_counts`` is an
    integer, and the model has no field that could carry an item."""
    body = box_health.BoxHealthIn.model_validate(GOOD_BODY)
    for count in body.idle_counts.values():
        assert set(count.model_dump()) == set(agent_oauth.BOX_IDLE_LEAF_KEYS)
        assert all(type(v) is int for v in count.model_dump().values())
    assert set(box_health.BoxHealthIn.model_fields) == set(tools.BOX_HEALTH_BODY_KEYS)


@pytest.mark.parametrize("bad", [b for b in BAD_BODIES if set(b) <= set(
    tools.BOX_HEALTH_BODY_KEYS) and "account_note" not in b and "leases" not in b])
def test_the_edge_refuses_the_same_values_first(bad: dict[str, Any]) -> None:
    with pytest.raises(tools.ToolError):
        tools.check_input(tools.REPORT_BOX_HEALTH.input_schema, bad)


# ── Hermetic: the format-character rule (MCAP-1 fix round) ──────────────────


def test_the_bmp_class_is_the_cc_and_cf_of_unicodedata() -> None:
    """``agent_oauth.BOX_TEXT_REFUSED_BMP`` holds exactly the control and
    format characters of the Basic Multilingual Plane, as ``unicodedata``
    sorts them. ``box_text_refused`` holds the rule for every code point."""
    import unicodedata

    refused = re.compile(f"[{agent_oauth.BOX_TEXT_REFUSED_BMP}]")
    wrong = [
        hex(cp) for cp in range(0x10000)
        if bool(refused.fullmatch(chr(cp)))
        != (unicodedata.category(chr(cp)) in agent_oauth.BOX_TEXT_REFUSED_CATEGORIES)
    ]
    assert wrong == []
    # Trojan Source (fix round 2): the class is escapes only, never a raw
    # bidi or zero-width character in the source.
    assert agent_oauth.BOX_TEXT_REFUSED_BMP.isascii()
    assert agent_oauth.BOX_TEXT_REFUSED_CATEGORIES == ("Cc", "Cf")
    for spoof in ASTRAL_SPOOFS:
        assert agent_oauth.box_text_refused(spoof)
        assert not refused.search(spoof)
    assert not agent_oauth.box_text_refused("VJ PC") and not agent_oauth.box_text_refused("Büro 2")


#: The files of MCAP-1. None may hold a raw format or control character.
_SLICE_FILES = (
    "packages/acb_auth/acb_auth/agent_oauth.py",
    "apps/services/gateway/gateway/routes/box_health.py",
    "apps/services/agent_edge/agent_edge/tools.py",
    "scripts/machine_health_report.py",
    "scripts/machine_health/metorite-machine-health.service",
    "scripts/machine_health/metorite-machine-health.timer",
    "scripts/machine_health/metorite-machine-health.xml",
    "scripts/machine_health/com.metorite.machine-health.plist",
    "tests/unit/test_agent_box_health_r8.py",
    "tests/unit/test_machine_health_report.py",
    # LIMIT-1b (task 4703): the lanes take the same rule.
    "apps/services/gateway/gateway/routes/projects/limit_pause.py",
    "tests/unit/test_agent_limit_alerts_r8.py",
)


@pytest.mark.parametrize("name", _SLICE_FILES)
def test_the_slice_holds_no_raw_format_character(name: str) -> None:
    """Trojan Source (fix round 2): a raw bidi override or zero-width
    character in source text can make code read as other code. Each one in
    these files and in the migration is written as an escape."""
    import unicodedata

    for path in (_REPO / name, _capacity_migration_path()):
        text = path.read_text(encoding="utf-8")
        raw = sorted({
            f"U+{ord(c):04X}" for c in text
            if unicodedata.category(c) == "Cf"
            or (unicodedata.category(c) == "Cc" and c not in "\t\r\n")
        })
        assert raw == [], (path.name, raw)


@pytest.mark.parametrize("spoof", ASTRAL_SPOOFS)
def test_the_route_refuses_a_format_character_above_the_bmp(spoof: str) -> None:
    for key in ("host_label", "reporter_version"):
        with pytest.raises(ValidationError):
            box_health.BoxHealthIn.model_validate({key: spoof[:20]})


def test_the_edge_pattern_reads_in_python_and_in_ecmascript() -> None:
    """The schema pattern uses ``\\u`` escapes only, which a Python and an
    ECMAScript pattern read the same. No ``\\U`` and no ``\\x`` escape."""
    schema = tools.REPORT_BOX_HEALTH.input_schema["properties"]
    for key in ("host_label", "reporter_version"):
        pattern = schema[key]["pattern"]
        assert pattern == f"^[^{agent_oauth.BOX_TEXT_REFUSED_BMP}]+$"
        assert "\\U" not in pattern and "\\x" not in pattern
        assert re.fullmatch(pattern, "VJ PC") and not re.fullmatch(pattern, "VJ\u202ePC")


# ── Hermetic: the SQL names each capacity column (fix round, item 9) ────────


def _sql_list(sql: str, start: str, end: str) -> list[str]:
    """The comma list of *sql* between *start* and *end*, trimmed."""
    body = sql.split(start, 1)[1].split(end, 1)[0]
    return [part.strip() for part in body.replace("\n", " ").split(",") if part.strip()]


def test_the_sql_names_each_capacity_key() -> None:
    """A dropped column fails here with no database: the INSERT list, the
    VALUES list at the same place, the ``DO UPDATE SET`` and the read."""
    import inspect

    upsert = box_health._UPSERT_SQL
    columns = _sql_list(upsert, "INSERT INTO agent_box_health", "VALUES")
    columns = [c.strip("()") for c in columns]
    values = _sql_list(upsert, "VALUES (", "ON CONFLICT")
    values[-1] = values[-1].rstrip(")")
    assert len(columns) == len(values), (columns, values)
    source = inspect.getsource(box_health.store_report)
    for key in agent_oauth.BOX_CAPACITY_KEYS:
        assert key in columns, key
        param = values[columns.index(key)]
        assert param.startswith(":"), (key, param)
        assert f'"{param[1:]}": payload.{key},' in source, (key, param)
        assert re.search(rf"^\s+{key}\s+= EXCLUDED\.{key},?$", upsert, re.MULTILINE), key
        assert re.search(rf"\b{key}\b", box_health._MACHINES_SQL), key


# ── R8: the world ───────────────────────────────────────────────────────────


def _connection(seeder: w._Seeder, member: str, scopes: tuple[str, ...], *,
                box: str | None, live: str = "1 day") -> tuple[str, str]:
    """A connection and its one access token: ``(id, raw token)``. *box* is
    the box name of a connection of credential ``box``, as
    ``agent_tokens.create_box_connection`` writes one. ``None`` gives an
    OAuth connection."""
    client_id = agent_oauth.BOX_CLIENT_ID if box else OAUTH_CLIENT
    cid = str(seeder.one(
        "INSERT INTO agent_connection (organization_id, member_email, client_id,"
        " client_name, client_origin, scopes, pinned_projects, include_personal,"
        " credential, expires_at) VALUES (CAST(:o AS uuid), :m, :cid, :name, :origin,"
        " CAST(:scopes AS text[]), CAST(:pins AS uuid[]), false, :cred,"
        " now() + CAST(:live AS interval)) RETURNING id",
        o=seeder.org, m=member, cid=client_id, name=box or "Client",
        origin=ISSUER if box else OAUTH_ORIGIN, scopes=list(scopes), pins=[],
        cred="box" if box else "oauth", live=live))
    raw = agent_tokens.new_box_token() if box else agent_tokens.new_token()
    seeder.one("INSERT INTO agent_token (organization_id, connection_id, kind, token_hash,"
               " expires_at, client_id, resource, scope) VALUES (CAST(:o AS uuid),"
               " CAST(:c AS uuid), 'access', :h, now() + CAST(:tlive AS interval), :cid,"
               " :r, :s) RETURNING id",
               o=seeder.org, c=cid, h=agent_tokens.hash_token(raw), cid=client_id,
               r=RESOURCE, s=agent_oauth.box_scope_string(scopes),
               # An expired connection has an expired token too.
               tlive=live if live.startswith("-") else "1 hour")
    return cid, raw


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog, two tenants, members and connections."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_boxhealth"
    _clone_promoted_database(admin_url, dedicated)
    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)
    with create_engine(ded_admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{_APP_ROLE}')"
            f" THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                       "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text(f"GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO {_APP_ROLE}"))

    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for oid, slug in ((org_a, "boxhealth-a"), (org_b, "boxhealth-b")):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :s, :s)"), {"id": oid, "s": slug})
    a, b = w._Seeder(eng, org_a), w._Seeder(eng, org_b)
    a.member(OWNER_A, ["feature:projects"])
    a.member(MEMBER_A2, ["feature:projects"])
    a.member(ADMIN_A, ["feature:projects", "data:org:read"])
    b.member(MEMBER_B, ["feature:projects"])
    runner = (RUNNER,)
    write = ("projects:read", "projects:write")
    ws = SimpleNamespace(admin=eng, org_a=org_a, org_b=org_b, c={}, tok={}, org={})
    for name, seeder, member, scopes, box, live in (
            ("box_a", a, OWNER_A, runner, "metorite-home", "1 day"),
            # A box token with projects:* only, as task 1731 mints one.
            ("box_a_projects", a, OWNER_A, write, "metorite-projects", "1 day"),
            # An OAuth row with projects:write, and one that a hand edit made
            # name the runner scope too: it must never count for either.
            ("oauth_a", a, OWNER_A, write, None, "1 day"),
            ("oauth_a_runner", a, OWNER_A, (*write, RUNNER), None, "1 day"),
            ("box_revoked", a, OWNER_A, runner, "revoked-box", "1 day"),
            ("box_expired", a, OWNER_A, runner, "expired-box", "-1 minute"),
            ("box_b", b, MEMBER_B, runner, "b-box", "1 day"),
            # SW-77b: a box of a second member of org A, and the read
            # connections of the members.
            ("box_a2", a, MEMBER_A2, runner, "a2-box", "1 day"),
            ("read_a2", a, MEMBER_A2, ("projects:read",), None, "1 day"),
            ("read_admin_a", a, ADMIN_A, ("projects:read",), None, "1 day"),
            ("read_b", b, MEMBER_B, ("projects:read",), None, "1 day"),
            # FORGE-W10b: a box of the admin of org A, so the admin reads one
            # own machine and one machine of another person.
            ("box_admin_a", a, ADMIN_A, runner, "admin-box", "1 day")):
        ws.c[name], ws.tok[name] = _connection(seeder, member, scopes, box=box, live=live)
        ws.org[name] = seeder.org
    with eng.begin() as c:
        c.execute(text("UPDATE agent_connection SET revoked_at = now()"
                       " WHERE id = CAST(:c AS uuid)"), {"c": ws.c["box_revoked"]})
    ws.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    yield ws

    eng.dispose()
    w._drop_database(admin_url, dedicated)


@pytest.fixture
def live_app(monkeypatch, world):
    """The real gateway app at ``agent_edge_gateway_url``, with writes, box
    tokens and the heartbeat on, and no heartbeat row at the start."""
    from gateway.main import app as gateway_app

    settings = get_settings()
    for name, value in (
            ("agent_access_enabled", True), ("agent_access_writes_enabled", True),
            ("agent_access_orgs", "*"), ("agent_edge_signing_key", KEY),
            ("agent_edge_signing_key_previous", ""), ("agent_issuer", ISSUER),
            ("agent_resource", RESOURCE), ("agent_edge_gateway_url", "http://gateway.test"),
            ("agent_box_tokens_enabled", True), ("agent_box_health_orgs", "*"),
            ("agent_door_apps", "")):
        monkeypatch.setattr(settings, name, value, raising=False)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.setattr(access_module, "_tables_missing", False)
    fake = _FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(fake))
    invalidate_access()
    with world.admin.begin() as c:
        c.execute(text("DELETE FROM agent_box_health"))
    with gateway_client.use_transport(httpx.ASGITransport(app=warm(gateway_app))):
        try:
            yield world
        finally:
            invalidate_access()


@pytest.fixture
async def live(live_app):
    """:func:`live_app`, after one warm-up request to the gateway app, so the
    first tool call does not pass the edge's limit of one gateway request
    while the app builds (see ``test_mcp_edge_task_writes.live``)."""
    if not getattr(live_app, "warmed", False):
        r = await _signed(live_app, "box_a_projects", "GET", "/projects/tree")
        assert r.status_code == 200, r.text
        live_app.warmed = True
    return live_app


async def _in_scope(world, work) -> Any:
    """Run *work* in its own task, on the suite's non-privileged DSN."""
    async with tenant_engine_scope(world.app_dsn):
        return await asyncio.create_task(work())


async def _mcp(world, name: str, method: str, params: dict[str, Any],
               path: str = "/mcp") -> httpx.Response:
    message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=edge_app_module.create_app()),
                base_url=ISSUER) as client:
            return await client.post(path, content=json.dumps(message), headers={
                "authorization": f"Bearer {world.tok[name]}",
                "content-type": "application/json", "mcp-protocol-version": "2025-11-25"})
    return await _in_scope(world, go)


async def _call(world, name: str, tool: str = "report_box_health",
                **arguments: Any) -> httpx.Response:
    return await _mcp(world, name, "tools/call", {"name": tool, "arguments": arguments})


def _ok(r: httpx.Response) -> dict[str, Any]:
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert result["isError"] is False, result
    return result["structuredContent"]


def _error(r: httpx.Response) -> str:
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert result["isError"] is True, result
    return result["content"][0]["text"]


def _listed(r: httpx.Response) -> set[str]:
    assert r.status_code == 200, r.text
    return {t["name"] for t in r.json()["result"]["tools"]}


def _via(world, name: str) -> str:
    """The stamp that branch 0 expects of the connection *name*."""
    with world.admin.connect() as c:
        row = c.execute(text("SELECT client_origin, client_id, client_name, credential"
                             " FROM agent_connection WHERE id = CAST(:c AS uuid)"),
                        {"c": world.c[name]}).one()
    return agent_oauth.actor_via_for(
        row.client_origin, client_id=row.client_id, credential=row.credential,
        connection_id=world.c[name], client_name=row.client_name)


async def _signed(world, name: str, method: str, path: str,
                  body: dict[str, Any] | None = None) -> httpx.Response:
    """One request that the test signs itself, straight to the gateway app,
    past the checks of the edge."""
    from gateway.main import app as gateway_app

    raw = json.dumps(body).encode() if body is not None else b""
    headers = agent_signing.signed_headers(
        KEY, organization_id=world.org[name], connection_id=world.c[name],
        actor_via=_via(world, name), method=method, path=path, query="", body=raw)
    if body is not None:
        headers["Content-Type"] = "application/json"

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.request(method, path, headers=headers, content=raw)
    return await _in_scope(world, go)


async def _post(world, name: str, body: dict[str, Any]) -> httpx.Response:
    return await _signed(world, name, "POST", agent_oauth.BOX_HEALTH_ROUTE, body)


def _rows(world) -> list[Any]:
    with world.admin.connect() as c:
        return list(c.execute(text(
            "SELECT CAST(connection_id AS TEXT) AS cid, CAST(organization_id AS TEXT) AS org,"
            " member_email, mem_free_mb, disk_free_mb, load_1m, sessions, sign_in_state,"
            " account_state, quota_state, account_note, ci_lane_busy, leases, idle_counts,"
            " reported_at FROM agent_box_health ORDER BY reported_at")))


@_DB_GATE
class TestTheBoxWrites:
    """Done when 1."""

    async def test_a_box_token_writes_one_row_on_a_real_database(self, live):
        out = _ok(await _call(live, "box_a", **GOOD_BODY))
        assert out["reported_at"]
        rows = _rows(live)
        assert len(rows) == 1
        row = rows[0]
        assert (row.cid, row.org, row.member_email) == (live.c["box_a"], live.org_a, OWNER_A)
        assert (row.mem_free_mb, row.disk_free_mb, float(row.load_1m), row.sessions) == (
            4096, 81920, 1.25, 3)
        assert (row.sign_in_state, row.account_state, row.quota_state) == (
            "signed_in", "rate_limited", "near_limit")
        assert row.account_note == "until 14:00" and row.ci_lane_busy is True
        assert row.leases == {"database": 2, "port": 1}
        assert row.idle_counts == GOOD_BODY["idle_counts"]

    async def test_a_second_report_updates_the_same_row(self, live):
        _ok(await _call(live, "box_a", **GOOD_BODY))
        first = _rows(live)[0].reported_at
        _ok(await _call(live, "box_a", sessions=5, quota_state="limited"))
        rows = _rows(live)
        assert len(rows) == 1
        assert rows[0].sessions == 5 and rows[0].quota_state == "limited"
        assert rows[0].mem_free_mb is None and rows[0].leases == {}
        assert rows[0].sign_in_state == "unknown" and rows[0].idle_counts == {}
        assert rows[0].reported_at >= first

    async def test_the_runner_lists_its_tool_and_no_other(self, live):
        assert _listed(await _mcp(live, "box_a", "tools/list", {})) == {"report_box_health"}
        for other in ("oauth_a", "oauth_a_runner", "box_a_projects"):
            assert "report_box_health" not in _listed(
                await _mcp(live, other, "tools/list", {})), other

    async def test_the_runner_token_reaches_no_other_tool(self, live):
        """``box:runner`` covers its tool and nothing else, not even
        ``whoami``. Branch 0 refuses any other pair of a runner row."""
        assert _error(await _call(live, "box_a", "whoami")) == tools.TEXT_BOX_RUNNER_ONLY
        r = await _call(live, "box_a", "list_tasks")
        assert r.status_code == 403
        assert 'error="insufficient_scope"' in r.headers.get("www-authenticate", "")
        signed = await _signed(live, "box_a", "GET", "/projects/tree")
        assert signed.status_code == 403
        assert signed.json()["detail"] == agent_oauth.BOX_RUNNER_ONLY_CODE


@_DB_GATE
class TestWhoMayNotWrite:
    """Done when 2 and 3."""

    async def test_an_oauth_connection_with_projects_write_gets_403(self, live):
        """Branch 0: 403 ``box_only``, never 401, for an OAuth row, also one
        whose row names ``box:runner``. Nothing is written."""
        for name in ("oauth_a", "oauth_a_runner"):
            r = await _post(live, name, GOOD_BODY)
            assert r.status_code == 403, (name, r.text)
            assert r.json()["detail"] == agent_oauth.BOX_ONLY_CODE
        assert _rows(live) == []

    async def test_a_box_token_with_only_projects_scopes_gets_403(self, live):
        r = await _post(live, "box_a_projects", GOOD_BODY)
        assert r.status_code == 403 and r.json()["detail"] == agent_oauth.BOX_ONLY_CODE
        assert _error(await _call(live, "box_a_projects", **GOOD_BODY)) == tools.TEXT_BOX_ONLY
        assert _rows(live) == []

    async def test_an_oauth_connection_gets_a_tool_error_and_sends_nothing(
            self, live, monkeypatch):
        sent: list[Any] = []
        real = tools.gateway_write

        async def spy(*args: Any, **kwargs: Any) -> Any:
            sent.append(args)
            return await real(*args, **kwargs)

        monkeypatch.setattr(tools, "gateway_write", spy)
        for name in ("oauth_a", "oauth_a_runner"):
            assert _error(await _call(live, name, **GOOD_BODY)) == tools.TEXT_BOX_ONLY
        assert sent == [] and _rows(live) == []

    async def test_a_person_cannot_write_a_report(self, live):
        from gateway.main import app as gateway_app

        async def go() -> httpx.Response:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                         base_url="http://gateway.test") as client:
                return await client.post(
                    agent_oauth.BOX_HEALTH_ROUTE, json=GOOD_BODY,
                    headers={"Authorization": f"Bearer {INTERNAL}", "X-User-Email": OWNER_A})
        r = await _in_scope(live, go)
        assert r.status_code == 403 and r.json()["detail"] == agent_oauth.BOX_ONLY_CODE
        assert _rows(live) == []

    @pytest.mark.parametrize("name", ["box_revoked", "box_expired"])
    async def test_a_revoked_or_expired_token_gets_401_and_writes_nothing(self, live, name):
        assert (await _call(live, name, **GOOD_BODY)).status_code == 401
        assert (await _post(live, name, GOOD_BODY)).status_code == 401
        assert _rows(live) == []


@_DB_GATE
class TestTheFlag:
    """Done when 3: with the flag off, 404, and the tool is not listed."""

    async def test_the_flag_off_writes_nothing(self, live, monkeypatch):
        monkeypatch.setattr(get_settings(), "agent_box_health_orgs", live.org_b)
        assert (await _post(live, "box_a", GOOD_BODY)).status_code == 404
        assert "report_box_health" not in _listed(await _mcp(live, "box_a", "tools/list", {}))
        assert _error(await _call(live, "box_a", **GOOD_BODY)) == tools.TEXT_BOX_HEALTH_OFF
        assert _rows(live) == []
        # Org B is on the list, so its box still writes.
        _ok(await _call(live, "box_b", sessions=1))
        assert [r.org for r in _rows(live)] == [live.org_b]


@_DB_GATE
class TestTheTenant:
    """Done when 4 (R5)."""

    async def test_org_a_writes_only_an_org_a_row(self, live):
        from acb_common.db import tenant_session

        _ok(await _call(live, "box_a", sessions=1))

        async def count_in(org: str) -> list[str]:
            async def read() -> list[str]:
                async with tenant_session(org) as db:
                    return [str(r[0]) for r in (await db.execute(text(
                        "SELECT organization_id FROM agent_box_health"))).all()]
            return await _in_scope(live, read)
        assert await count_in(live.org_a) == [live.org_a]
        assert await count_in(live.org_b) == []
        _ok(await _call(live, "box_b", sessions=2))
        assert await count_in(live.org_b) == [live.org_b]
        assert {(r.org, r.cid) for r in _rows(live)} == {
            (live.org_a, live.c["box_a"]), (live.org_b, live.c["box_b"])}

    @pytest.mark.parametrize("field", ["organization_id", "connection_id", "member_email"])
    async def test_a_body_cannot_name_the_org_or_the_connection(self, live, field):
        value = {"organization_id": live.org_b, "connection_id": live.c["box_b"],
                 "member_email": MEMBER_B}[field]
        r = await _post(live, "box_a", {**GOOD_BODY, field: value})
        assert r.status_code == 422, r.text
        assert _error(await _call(live, "box_a", **{field: value})) == (
            f"The input {field!r} is not known.")
        assert _rows(live) == []

    async def test_the_suite_runs_as_a_role_that_cannot_bypass_rls(self, live):
        eng = create_engine(live.app_dsn)
        try:
            with eng.connect() as c:
                row = c.execute(text(
                    "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
                )).one()
        finally:
            eng.dispose()
        assert (row.rolsuper, row.rolbypassrls) == (False, False)

    async def test_the_live_table_forces_row_level_security(self, live):
        with live.admin.connect() as c:
            row = c.execute(text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
                " WHERE oid = to_regclass('agent_box_health')")).one()
            policies = c.execute(text(
                "SELECT qual IS NOT NULL AS using_, with_check IS NOT NULL AS check_"
                " FROM pg_policies WHERE policyname <> 'r8_owner_parity' AND tablename = 'agent_box_health'")).all()
        assert (row.relrowsecurity, row.relforcerowsecurity) == (True, True)
        assert policies and all(p.using_ and p.check_ for p in policies)


@_DB_GATE
class TestUntrustedValues:
    """Done when 6, through the real route and the real CHECKs."""

    @pytest.mark.parametrize("spoof", ASTRAL_SPOOFS)
    async def test_a_format_character_above_the_bmp_is_refused(self, live, spoof):
        """MCAP-1 fix round: the edge run refuses it with no request, and
        the route refuses it too. Nothing is written."""
        for key in ("host_label", "reporter_version"):
            assert _error(await _call(live, "box_a", **{key: spoof})) == (
                tools.TEXT_BOX_TEXT_REFUSED.format(name=key))
            r = await _post(live, "box_a", {key: spoof})
            assert r.status_code == 422, r.text
        assert _rows(live) == []

    @pytest.mark.parametrize("bad", BAD_BODIES)
    async def test_the_route_answers_422_and_writes_nothing(self, live, bad):
        r = await _post(live, "box_a", bad)
        assert r.status_code == 422, (bad, r.text)
        assert _rows(live) == []

    async def test_the_edge_refuses_a_control_character_in_the_note(self, live):
        assert _error(await _call(live, "box_a", account_note="ok\x1b[31m")) == (
            tools.TEXT_BOX_NOTE_CONTROL)
        assert _rows(live) == []

    @pytest.mark.parametrize("column,value", [
        ("load_1m", "2000"), ("quota_state", "'full'"), ("account_note", "E'a\\x07b'"),
        ("idle_counts", "'{\"S9\": {\"did\": 1, \"would\": 1}}'::jsonb"),
        ("leases", "'[1]'::jsonb"), ("sessions", "-1"),
    ])
    async def test_the_checks_refuse_a_bad_row(self, live, column, value):
        """The CHECKs hold the rules too, for a writer that skipped the
        model. Each insert of the admin fails, and nothing is written."""
        from sqlalchemy.exc import IntegrityError

        with pytest.raises(IntegrityError), live.admin.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
                      {"t": live.org_a})
            c.execute(text(
                f"INSERT INTO agent_box_health (connection_id, member_email, {column})"
                f" VALUES (CAST(:c AS uuid), :m, {value})"),
                {"c": live.c["box_a"], "m": OWNER_A})
        assert _rows(live) == []


# ── SW-77b: the read and "offline" ──────────────────────────────────────────


def _seed_row(world, name: str, member: str, *, at: str = "now()",
              note: str | None = None) -> None:
    """One row of the machine record for the box connection *name*, written
    by the admin with its org, so a test sets ``reported_at`` itself."""
    with world.admin.begin() as c:
        c.execute(text(
            "INSERT INTO agent_box_health (organization_id, connection_id, member_email,"
            f" reported_at, sessions, quota_state, account_note) VALUES (CAST(:o AS uuid),"
            f" CAST(:c AS uuid), :m, {at}, 2, 'ok', :n)"),
            {"o": world.org[name], "c": world.c[name], "m": member, "n": note})


async def _person_get(world, email: str, path: str = MACHINES) -> httpx.Response:
    """One GET of a signed-in person, through the internal token."""
    from gateway.main import app as gateway_app

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.get(path, headers={
                "Authorization": f"Bearer {INTERNAL}", "X-User-Email": email})
    return await _in_scope(world, go)


def _boxes(r: httpx.Response) -> dict[str, dict[str, Any]]:
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["offline_after_s"] == 180 and body["truncated"] is False
    return {m["connection_id"]: m for m in body["machines"]}


@pytest.fixture
def three_boxes(live):
    """A box of OWNER_A and of MEMBER_A2 in org A, and a box of org B."""
    _seed_row(live, "box_a", OWNER_A, note="secret note of a")
    _seed_row(live, "box_a2", MEMBER_A2)
    _seed_row(live, "box_b", MEMBER_B)
    return live


@_DB_GATE
class TestTheRead:
    """Done when 9 to 11."""

    async def test_a_member_reads_only_own_boxes(self, three_boxes):
        live = three_boxes
        assert set(_boxes(await _person_get(live, OWNER_A))) == {live.c["box_a"]}
        assert set(_boxes(await _person_get(live, MEMBER_A2))) == {live.c["box_a2"]}
        out = _ok(await _call(live, "read_a2", "list_agent_machines"))
        assert [m["connection_id"] for m in out["machines"]] == [live.c["box_a2"]]
        assert out["machines"][0]["member"] == MEMBER_A2

    async def test_the_holder_of_org_read_reads_every_box_of_the_org(self, three_boxes):
        live = three_boxes
        assert set(_boxes(await _person_get(live, ADMIN_A))) == {
            live.c["box_a"], live.c["box_a2"]}
        out = _ok(await _call(live, "read_admin_a", "list_agent_machines"))
        assert {m["connection_id"] for m in out["machines"]} == {
            live.c["box_a"], live.c["box_a2"]}
        assert live.c["box_b"] not in {m["connection_id"] for m in out["machines"]}

    async def test_org_b_reads_only_its_own_box(self, three_boxes):
        live = three_boxes
        assert set(_boxes(await _person_get(live, MEMBER_B))) == {live.c["box_b"]}
        out = _ok(await _call(live, "read_b", "list_agent_machines"))
        assert [m["connection_id"] for m in out["machines"]] == [live.c["box_b"]]

    async def test_the_read_carries_the_record_and_no_note(self, live):
        """The real writer, then the real read. ``account_note`` stays out."""
        _ok(await _call(live, "box_a", **GOOD_BODY))
        row = _boxes(await _person_get(live, OWNER_A))[live.c["box_a"]]
        assert "account_note" not in row
        assert row["member_email"] == OWNER_A and row["offline"] is False
        assert (row["mem_free_mb"], row["disk_free_mb"], row["load_1m"], row["sessions"]) == (
            4096, 81920, 1.25, 3)
        assert (row["sign_in_state"], row["account_state"], row["quota_state"]) == (
            "signed_in", "rate_limited", "near_limit")
        assert row["ci_lane_busy"] is True and row["leases"] == {"database": 2, "port": 1}
        assert row["idle_counts"] == GOOD_BODY["idle_counts"]
        out = _ok(await _call(live, "oauth_a", "list_agent_machines"))
        (box,) = out["machines"]
        assert "account_note" not in box and "until 14:00" not in json.dumps(out)
        assert box["leases"] == {"database": 2, "port": 1} and box["load_1m"] == 1.25

    async def test_a_query_cannot_widen_the_read(self, three_boxes):
        """R5: the route reads no input. A query that names an org, a member
        or ``all`` changes nothing."""
        live = three_boxes
        path = (f"{MACHINES}?organization_id={live.org_b}&member_email={MEMBER_A2}"
                "&all=true")
        assert set(_boxes(await _person_get(live, OWNER_A, path))) == {live.c["box_a"]}

    async def test_the_cli_versions_come_from_the_stored_column(
            self, three_boxes, monkeypatch):
        """CLI-3a: the read takes ``agents`` from the row. Off, no key. On,
        the same list on the route and on the tool, and no new row."""
        live = three_boxes
        with live.admin.begin() as c:
            c.execute(text(
                "UPDATE agent_box_health SET agents = CAST(:a AS jsonb)"
                " WHERE connection_id = CAST(:c AS uuid)"),
                {"c": live.c["box_a"], "a": json.dumps([{
                    "agent": "claude", "version": "2.1.357", "signed_in": "yes",
                    "proof": "live"}])})
        assert "clis" not in _boxes(await _person_get(live, OWNER_A))[live.c["box_a"]]
        monkeypatch.setattr(get_settings(), "forge_cli_orgs", live.org_a)
        rows = _boxes(await _person_get(live, OWNER_A))
        assert set(rows) == {live.c["box_a"]}
        assert rows[live.c["box_a"]]["clis"] == [{"agent": "claude", "version": "2.1.357"}]
        (box,) = _ok(await _call(live, "oauth_a", "list_agent_machines"))["machines"]
        assert box["clis"] == [{"agent": {"untrusted_text": "claude"},
                                "version": {"untrusted_text": "2.1.357"}}]

    async def test_a_needed_version_comes_and_goes_with_the_sync(self, live, monkeypatch):
        """CLI-4a N2 and N3 (§20.8): the real sync, then the real read. A
        report with no key stores no key, and it clears the value before it."""
        monkeypatch.setattr(get_settings(), "forge_cli_orgs", live.org_a)

        async def seen(**mark: str) -> tuple[Any, Any]:
            r = await _signed(live, "box_a", "POST", agent_oauth.FOREMAN_SYNC_ROUTE, {
                "instance": "1" * 16, "machine": "a" * 32, "foreman_version": "0.4.0",
                "agents": [{"agent": "claude", "version": "2.1.300", **mark}]})
            assert r.status_code == 200, r.text
            with live.admin.connect() as c:
                stored = c.execute(text(
                    "SELECT agents FROM agent_box_health WHERE connection_id = CAST(:c AS uuid)"),
                    {"c": live.c["box_a"]}).scalar_one()
            return stored, _boxes(await _person_get(live, OWNER_A))[live.c["box_a"]]["clis"]

        stored = {"agent": "claude", "version": "2.1.300", "signed_in": "unknown",
                  "proof": "untested"}
        shown = {"agent": "claude", "version": "2.1.300"}
        assert await seen() == ([stored], [shown])
        for value in ("2.1.326", "unknown"):
            mark = {"needs_update": value}
            assert await seen(**mark) == ([{**stored, **mark}], [{**shown, **mark}])
        assert await seen() == ([stored], [shown])


@_DB_GATE
class TestOffline:
    """Done when 12: a fixed clock cuts "offline" at 3 minutes."""

    async def test_a_fixed_clock_cuts_offline_at_three_minutes(self, live, monkeypatch):
        fixed = datetime(2026, 11, 29, 12, 0, 0, tzinfo=UTC)
        monkeypatch.setattr(box_health, "_fixed_now", fixed)
        for name, age in (("box_a", 179), ("box_a2", 181)):
            _seed_row(live, name, OWNER_A if name == "box_a" else MEMBER_A2,
                      at=f"CAST('{(fixed - timedelta(seconds=age)).isoformat()}'"
                         " AS timestamptz)")
        boxes = _boxes(await _person_get(live, ADMIN_A))
        assert boxes[live.c["box_a"]]["offline"] is False
        assert boxes[live.c["box_a2"]]["offline"] is True
        out = _ok(await _call(live, "read_admin_a", "list_agent_machines"))
        offline = {m["connection_id"]: m["offline"] for m in out["machines"]}
        assert offline == {live.c["box_a"]: False, live.c["box_a2"]: True}

    async def test_exactly_three_minutes_is_not_yet_offline(self, live, monkeypatch):
        """"Older than 3 minutes" is strict: a row of exactly 180 s is online
        (verifier finding 3: a `<=` would pass every other test)."""
        fixed = datetime(2026, 11, 29, 12, 0, 0, tzinfo=UTC)
        monkeypatch.setattr(box_health, "_fixed_now", fixed)
        _seed_row(live, "box_a", OWNER_A,
                  at=f"CAST('{(fixed - timedelta(seconds=180)).isoformat()}' AS timestamptz)")
        boxes = _boxes(await _person_get(live, ADMIN_A))
        assert boxes[live.c["box_a"]]["offline"] is False

    async def test_the_cap_cuts_the_list_and_says_so(self, live, monkeypatch):
        """Verifier finding 2 (R7): with a cap of 1 and two boxes, the read
        returns one box and `truncated: true`, through the route and the tool."""
        monkeypatch.setattr(agent_oauth, "BOX_MACHINES_MAX", 1)
        _seed_row(live, "box_a", OWNER_A)
        _seed_row(live, "box_a2", MEMBER_A2)
        r = await _person_get(live, ADMIN_A)
        assert r.status_code == 200, r.text
        body = r.json()
        assert len(body["machines"]) == 1 and body["truncated"] is True
        out = _ok(await _call(live, "read_admin_a", "list_agent_machines"))
        assert len(out["machines"]) == 1 and out["truncated"] is True
        monkeypatch.setattr(agent_oauth, "BOX_MACHINES_MAX", 2)
        body = (await _person_get(live, ADMIN_A)).json()
        assert len(body["machines"]) == 2 and body["truncated"] is False

    async def test_the_database_clock_decides_in_production(self, live):
        assert box_health._fixed_now is None
        _seed_row(live, "box_a", OWNER_A, at="now() - interval '10 seconds'")
        _seed_row(live, "box_a2", MEMBER_A2, at="now() - interval '10 minutes'")
        boxes = _boxes(await _person_get(live, ADMIN_A))
        assert boxes[live.c["box_a"]]["offline"] is False
        assert boxes[live.c["box_a2"]]["offline"] is True


@_DB_GATE
class TestTheReadGates:
    """Done when 13: the flag and the runner token."""

    async def test_the_flag_off_answers_404_and_hides_the_tool(self, three_boxes, monkeypatch):
        live = three_boxes
        monkeypatch.setattr(get_settings(), "agent_box_health_orgs", live.org_b)
        assert (await _person_get(live, ADMIN_A)).status_code == 404
        assert (await _signed(live, "read_admin_a", "GET", MACHINES)).status_code == 404
        assert "list_agent_machines" not in _listed(
            await _mcp(live, "read_admin_a", "tools/list", {}))
        assert _error(await _call(live, "read_admin_a", "list_agent_machines")) == (
            tools.TEXT_BOX_HEALTH_OFF)
        # Org B is on the list, so its member still reads its box.
        assert set(_boxes(await _person_get(live, MEMBER_B))) == {live.c["box_b"]}
        assert "list_agent_machines" in _listed(await _mcp(live, "read_b", "tools/list", {}))

    async def test_a_runner_token_gets_403(self, three_boxes):
        live = three_boxes
        signed = await _signed(live, "box_a", "GET", MACHINES)
        assert signed.status_code == 403
        assert signed.json()["detail"] == agent_oauth.BOX_RUNNER_ONLY_CODE
        r = await _call(live, "box_a", "list_agent_machines")
        assert r.status_code == 403
        assert 'error="insufficient_scope"' in r.headers.get("www-authenticate", "")
        assert "list_agent_machines" not in _listed(await _mcp(live, "box_a", "tools/list", {}))


# ── MCAP-1: the capacity fields ─────────────────────────────────────────────


#: The NUMERIC columns of MCAP-1. The driver gives a ``Decimal``.
_PCT_KEYS = ("cpu_pct", "cpu_pct_peak_15m", "disk_busy_pct")


class _Captured(Exception):
    """The fake opener stops the reporter here, before any network."""


def _reporter() -> Any:
    """``scripts/machine_health_report.py``, loaded from its path."""
    import importlib.util
    import sys

    path = _REPO / "scripts" / "machine_health_report.py"
    spec = importlib.util.spec_from_file_location("machine_health_report", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["machine_health_report"] = module
    spec.loader.exec_module(module)
    return module


def _capacity_rows(world) -> list[dict[str, Any]]:
    """The capacity columns of each row, as the admin reads them."""
    with world.admin.connect() as c:
        rows = c.execute(text(
            "SELECT CAST(connection_id AS TEXT) AS cid, "
            + ", ".join(agent_oauth.BOX_CAPACITY_KEYS)
            + " FROM agent_box_health ORDER BY reported_at")).mappings().all()
    out: list[dict[str, Any]] = []
    for row in rows:
        one = dict(row)
        for key in _PCT_KEYS:
            if one[key] is not None:
                one[key] = float(one[key])
        out.append(one)
    return out


@_DB_GATE
class TestTheCapacityFields:
    """Done when 14 to 17 (MCAP-1)."""

    async def test_the_write_and_the_read_carry_the_fields(self, live):
        """The real edge, the real route and the real columns, both ways. The
        percents read back as written (NUMERIC, not REAL)."""
        _ok(await _call(live, "box_a", **GOOD_BODY, **CAPACITY))
        (row,) = _capacity_rows(live)
        assert row == {"cid": live.c["box_a"], **CAPACITY}
        read = _boxes(await _person_get(live, OWNER_A))[live.c["box_a"]]
        assert {k: read[k] for k in agent_oauth.BOX_CAPACITY_KEYS} == CAPACITY
        assert "account_note" not in read
        out = _ok(await _call(live, "oauth_a", "list_agent_machines"))
        (box,) = out["machines"]
        numbers = {k: v for k, v in CAPACITY.items() if k not in (
            "os", "host_label", "reporter_version")}
        assert {k: box[k] for k in numbers} == numbers
        assert box["os"] == "windows"
        assert box["host_label"] == {"untrusted_text": "VJ PC"}
        assert box["reporter_version"] == {"untrusted_text": "1.0.0"}

    async def test_a_second_report_replaces_each_field(self, live):
        """Each column is in ``DO UPDATE SET``: a second report with other
        values replaces each one, and a report with none sets each to null."""
        _ok(await _call(live, "box_a", **CAPACITY))
        _ok(await _call(live, "box_a", **CAPACITY_2))
        (row,) = _capacity_rows(live)
        assert row == {"cid": live.c["box_a"], **CAPACITY_2}
        r = await _post(live, "box_a", {k: None for k in agent_oauth.BOX_CAPACITY_KEYS})
        assert r.status_code == 200, r.text
        (row,) = _capacity_rows(live)
        assert row == {"cid": live.c["box_a"], **dict.fromkeys(agent_oauth.BOX_CAPACITY_KEYS)}

    async def test_null_is_accepted_for_each_field(self, live):
        """A field that the OS cannot give goes as null, through the route
        and through the edge, and the record holds null."""
        nulls = dict.fromkeys(agent_oauth.BOX_CAPACITY_KEYS)
        r = await _post(live, "box_a", {**nulls, "sessions": 1})
        assert r.status_code == 200, r.text
        _ok(await _call(live, "box_a", **{**nulls, "cpu_pct": 5.5}))
        (row,) = _capacity_rows(live)
        assert row == {"cid": live.c["box_a"], **nulls, "cpu_pct": 5.5}
        read = _boxes(await _person_get(live, OWNER_A))[live.c["box_a"]]
        assert read["cpu_pct"] == 5.5 and read["host_label"] is None
        assert read["mem_total_mb"] is None and read["os"] is None

    async def test_org_b_capacity_never_shows_in_org_a(self, live):
        """R5: the capacity of an org B box stays in org B, also for the
        holder of ``data:org:read`` in org A."""
        _ok(await _call(live, "box_b", **{**CAPACITY, "host_label": "b-only-label"}))
        _ok(await _call(live, "box_a", **CAPACITY_2))
        admin = _boxes(await _person_get(live, ADMIN_A))
        assert set(admin) == {live.c["box_a"]}
        assert admin[live.c["box_a"]]["host_label"] == "metorite-home"
        out = _ok(await _call(live, "read_admin_a", "list_agent_machines"))
        assert "b-only-label" not in json.dumps(out)
        b = _boxes(await _person_get(live, MEMBER_B))
        assert b[live.c["box_b"]]["host_label"] == "b-only-label"

    async def test_the_read_carries_room_for_and_its_limit(self, live, monkeypatch):
        """MCAP-4. The real writer, the real columns and the real read. The
        read holds ``room_for`` and ``room_limit`` from ``machine_room``, on
        the route and through the edge. A row with no capacity reads null and
        ``not_reported``. An offline row reads 0 and ``offline``. Mutation:
        drop the two keys from ``_machine`` -> red."""
        body = {**GOOD_BODY, "quota_state": "ok", "account_state": "ok",
                **CAPACITY, "mem_free_min_15m_mb": 12000}
        _ok(await _call(live, "box_a", **body))
        # RAM: floor((12000 - 3276.8) / 2048) = 4. CPU: floor(12.8 - 1.25) = 11.
        row = _boxes(await _person_get(live, OWNER_A))[live.c["box_a"]]
        assert (row["room_for"], row["room_limit"]) == (4, "ram")
        out = _ok(await _call(live, "oauth_a", "list_agent_machines"))
        (box,) = out["machines"]
        assert (box["room_for"], box["room_limit"]) == (4, "ram")
        # The quota binds when it is near its limit.
        _ok(await _call(live, "box_a", **{**body, "quota_state": "near_limit"}))
        row = _boxes(await _person_get(live, OWNER_A))[live.c["box_a"]]
        assert (row["room_for"], row["room_limit"]) == (0, "quota")
        # A seeded row with no capacity, then the same row offline.
        _seed_row(live, "box_a2", MEMBER_A2)
        row = _boxes(await _person_get(live, MEMBER_A2))[live.c["box_a2"]]
        assert (row["room_for"], row["room_limit"]) == (None, "not_reported")
        monkeypatch.setattr(box_health, "_fixed_now",
                            datetime.now(UTC) + timedelta(minutes=10))
        row = _boxes(await _person_get(live, MEMBER_A2))[live.c["box_a2"]]
        assert row["offline"] is True
        assert (row["room_for"], row["room_limit"]) == (0, "offline")

    @pytest.mark.parametrize("column,value", [
        ("mem_total_mb", "-1"), ("mem_free_min_15m_mb", "10000001"), ("cpu_count", "0"),
        ("cpu_count", "1025"), ("cpu_pct", "100.5"), ("cpu_pct_peak_15m", "-1"),
        ("disk_total_mb", "-1"), ("disk_busy_pct", "101"), ("os", "'plan9'"),
        ("host_label", "''"), ("host_label", "E'VJ\\x07PC'"), ("host_label", "repeat('x', 61)"),
        ("reporter_version", "repeat('1', 21)"), ("reporter_version", "E'1\\x1b'"),
        # MCAP-1 fix round 2: the DB itself refuses a format character,
        # a bidi override, a zero-width space and a tag above U+FFFF.
        ("host_label", "E'VJ\\u202ePC'"), ("host_label", "E'VJ\\u200bPC'"),
        ("host_label", "E'VJ\\U000e0001PC'"), ("reporter_version", "E'1.0\\ufeff'"),
    ])
    async def test_the_checks_refuse_a_bad_capacity_row(self, live, column, value):
        """The CHECKs hold the rules too, for a writer that skipped the
        model."""
        from sqlalchemy.exc import IntegrityError

        with pytest.raises(IntegrityError), live.admin.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
                      {"t": live.org_a})
            c.execute(text(
                f"INSERT INTO agent_box_health (connection_id, member_email, {column})"
                f" VALUES (CAST(:c AS uuid), :m, {value})"),
                {"c": live.c["box_a"], "m": OWNER_A})
        assert _rows(live) == []

    async def test_the_reporter_request_lands_through_the_real_edge(self, live):
        """The seam of the reporter: the request that
        ``scripts/machine_health_report.py`` builds, with a real runner token,
        replayed to the real edge and the real gateway. The answer parses
        with the reporter's own parser, and the row holds the numbers."""
        mhr = _reporter()
        seen: list[Any] = []

        def capture(request: Any, timeout: float) -> Any:
            seen.append((request, timeout))
            raise _Captured

        mib = 1024 * 1024
        reading = mhr.Reading(
            os_word="linux", host_name="metorite-home", mem_total_bytes=16384 * mib,
            mem_free_bytes=4096 * mib, cpu_count=8, cpu_pct_now=25.0, load_1m=1.5,
            disk_total_bytes=500_000 * mib, disk_free_bytes=200_000 * mib,
            processes=("claude", "claude", "/home/alice/secret.sh"))
        payload = mhr.collect(reading, {}, now=1_764_500_000.0, label="metorite-home")
        with pytest.raises(_Captured):
            mhr.send(f"{ISSUER}/mcp", live.tok["box_a"], payload, opener=capture)
        ((request, timeout),) = seen
        assert timeout == 10

        async def go() -> httpx.Response:
            async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=edge_app_module.create_app()),
                    base_url=ISSUER) as client:
                return await client.post(
                    "/mcp", content=request.data, headers=dict(request.header_items()))
        r = await _in_scope(live, go)
        assert r.status_code == 200, r.text
        answer = mhr._answer(r.text)
        assert answer["result"]["isError"] is False, answer
        assert answer["result"]["structuredContent"]["reported_at"]
        (row,) = _capacity_rows(live)
        assert row == {
            "cid": live.c["box_a"], "mem_total_mb": 16384, "mem_free_min_15m_mb": 4096,
            "cpu_count": 8, "cpu_pct": 25.0, "cpu_pct_peak_15m": 25.0,
            "disk_total_mb": 500_000, "disk_busy_pct": None, "os": "linux",
            "host_label": "metorite-home", "reporter_version": mhr.REPORTER_VERSION}
        (full,) = _rows(live)
        assert (full.sessions, full.mem_free_mb, float(full.load_1m)) == (2, 4096, 1.5)

    async def test_the_migration_runs_twice(self, live):
        """Idempotent: a second run of the MCAP-1 file adds nothing, and each
        CHECK stays one valid constraint."""
        from tests.unit._tenant_ladder import _exec_file

        def shape() -> list[tuple[str, bool]]:
            with live.admin.connect() as c:
                return [tuple(r) for r in c.execute(text(
                    "SELECT conname, convalidated FROM pg_constraint"
                    " WHERE conrelid = to_regclass('agent_box_health')"
                    " ORDER BY conname")).all()]

        def columns() -> list[str]:
            with live.admin.connect() as c:
                return [r[0] for r in c.execute(text(
                    "SELECT column_name FROM information_schema.columns"
                    " WHERE table_name = 'agent_box_health' ORDER BY ordinal_position"))]

        before, cols = shape(), columns()
        for name in ("agent_box_health_capacity", "agent_box_health_os",
                     "agent_box_health_labels"):
            assert (name, True) in before, name
        # LIMIT-1b adds its three columns after the ten of MCAP-1.
        start = cols.index(agent_oauth.BOX_CAPACITY_KEYS[0])
        assert cols[start:start + 10] == list(agent_oauth.BOX_CAPACITY_KEYS)
        with live.admin.begin() as c:
            _exec_file(c, str(_capacity_migration_path()))
        assert shape() == before and columns() == cols

    async def test_the_limits_migration_runs_twice(self, live):
        """LIMIT-1b. A second run of the limits file adds nothing, and its
        CHECK stays one valid constraint."""
        from tests.unit._tenant_ladder import _exec_file

        def shape() -> list[tuple[Any, ...]]:
            with live.admin.connect() as c:
                return [tuple(r) for r in c.execute(text(
                    "SELECT conname, convalidated FROM pg_constraint"
                    " WHERE conrelid = to_regclass('agent_box_health')"
                    " UNION ALL SELECT column_name, true FROM information_schema.columns"
                    " WHERE table_name = 'agent_box_health' ORDER BY 1")).all()]

        before = shape()
        assert ("agent_box_health_limits", True) in before
        for name in ("limits", "limits_at", "limits_notified"):
            assert (name, True) in before, name
        with live.admin.begin() as c:
            _exec_file(c, str(_limits_migration_path()))
        assert shape() == before
        # FLEET-3: a second run of the bound file gives the same valid CHECK.
        with live.admin.begin() as c:
            _exec_file(c, str(_limits_three_migration_path()))
        assert shape() == before


def test_the_edge_keeps_each_value_in_its_shape() -> None:
    """The edge drops a value out of its shape, and passes no note."""
    out = tools.agent_machines({"machines": [{
        "connection_id": "not-an-id", "member_email": "x\ny", "reported_at": "soon",
        "offline": "yes", "mem_free_mb": "1", "load_1m": True, "sessions": 2.5,
        "sign_in_state": "admin", "quota_state": "ok", "ci_lane_busy": "true",
        "account_note": "secret", "leases": {"BAD KEY": 1, "port": -1, "db": 2},
        "idle_counts": {"S9": {"did": 1, "would": 1}, "S1": {"did": "1", "would": 3}},
    }], "truncated": False})
    (box,) = out["machines"]
    assert "account_note" not in box and "secret" not in json.dumps(out)
    assert box["connection_id"] is None and box["reported_at"] is None
    assert box["offline"] is False and box["mem_free_mb"] is None
    assert box["load_1m"] is None and box["sessions"] is None
    assert box["sign_in_state"] is None and box["quota_state"] == "ok"
    assert box["ci_lane_busy"] is None and box["leases"] == {"db": 2}
    assert box["idle_counts"] == {"S1": {"did": 0, "would": 3}}
    assert isinstance(box["member"], dict)
    # LIMIT-1b: the gateway sent no `limits`, so the edge omits the key too.
    assert set(box) == set(tools.LIST_AGENT_MACHINES.output_schema["properties"][
        "machines"]["items"]["properties"]) - {"limits", "clis"}
    # MCAP-1: a capacity value out of its shape reads None, and the text of a
    # box (the label, the version) leaves as untrusted text only.
    for key in agent_oauth.BOX_CAPACITY_KEYS:
        assert box[key] is None, key


@pytest.mark.parametrize("key,bad", [
    ("mem_total_mb", "1"), ("mem_total_mb", -1), ("mem_total_mb", agent_oauth.BOX_MB_MAX + 1),
    ("mem_free_min_15m_mb", 1.5), ("disk_total_mb", True), ("cpu_count", 0),
    ("cpu_count", agent_oauth.BOX_CPU_COUNT_MAX + 1), ("cpu_pct", True), ("cpu_pct", 100.5),
    ("cpu_pct", float("nan")), ("cpu_pct_peak_15m", -1), ("disk_busy_pct", "1"),
    ("os", "plan9"), ("os", 1), ("host_label", 5), ("reporter_version", ["1"]),
])
def test_the_edge_drops_a_capacity_value_out_of_its_shape(key: str, bad: Any) -> None:
    (box,) = tools.agent_machines({"machines": [{key: bad}]})["machines"]
    assert box[key] is None


def test_the_edge_keeps_the_capacity_in_its_shape() -> None:
    """MCAP-1. The numbers pass, the OS word passes, and the label and the
    version leave as untrusted text, also when they hold a new line."""
    (box,) = tools.agent_machines({"machines": [{
        **CAPACITY, "host_label": "VJ\nPC <b>", "reporter_version": "1.0.0"}]})["machines"]
    assert {k: box[k] for k in ("mem_total_mb", "mem_free_min_15m_mb", "cpu_count",
                                "cpu_pct", "cpu_pct_peak_15m", "disk_total_mb",
                                "disk_busy_pct", "os")} == {
        k: CAPACITY[k] for k in ("mem_total_mb", "mem_free_min_15m_mb", "cpu_count",
                                 "cpu_pct", "cpu_pct_peak_15m", "disk_total_mb",
                                 "disk_busy_pct", "os")}
    assert box["host_label"] == {"untrusted_text": "VJ\nPC <b>"}
    assert box["reporter_version"] == {"untrusted_text": "1.0.0"}


@pytest.mark.parametrize("room_for,room_limit,want", [
    (3, "ram", (3, "ram")), (0, "offline", (0, "offline")),
    (None, "not_reported", (None, "not_reported")),
    (-1, "cpu", (None, "cpu")), (True, "disk", (None, "disk")), ("2", "quota", (None, "quota")),
    (2.5, "RAM", (None, None)), (1, "gpu", (1, None)), (1, None, (1, None)),
])
def test_the_edge_keeps_the_room_in_its_shape(room_for: Any, room_limit: Any,
                                              want: tuple[Any, Any]) -> None:
    """MCAP-4. The edge pins ``room_for`` (a count or null) and ``room_limit``
    (a word of ``capacity_advice.ROOM_LIMITS`` or null). A value out of its
    shape reads null. Mutation: drop either key from ``machine()`` -> red."""
    from acb_common.capacity_advice import ROOM_LIMITS

    props = tools.LIST_AGENT_MACHINES.output_schema["properties"]["machines"]["items"][
        "properties"]
    assert {"room_for", "room_limit"} <= set(props)
    (box,) = tools.agent_machines({"machines": [
        {"room_for": room_for, "room_limit": room_limit}]})["machines"]
    assert (box["room_for"], box["room_limit"]) == want
    assert set(tools._ROOM_LIMIT_WORDS) == set(ROOM_LIMITS)


def test_the_body_and_the_read_share_the_capacity_keys() -> None:
    """MCAP-1. The model, the edge input, the edge read and the gateway read
    each name the ten capacity keys."""
    keys = set(agent_oauth.BOX_CAPACITY_KEYS)
    assert keys <= set(box_health.BoxHealthIn.model_fields)
    assert keys <= set(tools.REPORT_BOX_HEALTH.input_schema["properties"])
    assert keys <= set(tools.LIST_AGENT_MACHINES.output_schema["properties"][
        "machines"]["items"]["properties"])
    row = SimpleNamespace(
        connection_id="c", member_email="m", reported_at=datetime(2026, 11, 30, tzinfo=UTC),
        offline=False, mem_free_mb=None, disk_free_mb=None, load_1m=None, sessions=None,
        sign_in_state="unknown", account_state="unknown", quota_state="unknown",
        ci_lane_busy=None, leases={}, idle_counts={}, **CAPACITY)
    read = box_health._machine(row)
    assert keys <= set(read) and "account_note" not in read
    assert {k: read[k] for k in keys} == CAPACITY
    # MCAP-4: RAM floor((3900 - 3276.8) / 2048) = 0 binds before the CPU
    # (cpu_pct with no load_1m: floor(12.8 - 1.968) = 10).
    assert (read["room_for"], read["room_limit"]) == (0, "ram")


def test_the_read_tool_is_a_read_that_a_runner_never_covers() -> None:
    tool = tools.LIST_AGENT_MACHINES
    assert tool.required_scope == agent_oauth.PROJECTS_READ and tool.method == "GET"
    assert tool.box is False and tool.box_read is True
    assert ("GET", MACHINES) in agent_oauth.MCP_ROUTES
    assert ("GET", MACHINES) not in agent_oauth.BOX_WRITE_ROUTES
    assert not tools._covered(tool, frozenset({RUNNER}))


def test_the_lookup_of_a_box_carries_its_credential() -> None:
    """The bearer passes the row's credential to the ONE rule. A lookup of a
    box with the runner scope gives the runner scope, and the same lookup as
    an OAuth credential gives none."""
    from agent_edge import bearer

    from tests.unit.test_mcp_edge_protocol import _lookup

    found = dataclasses.replace(_lookup(scope=RUNNER, scopes=(RUNNER,)),
                                credential=agent_oauth.BOX_CREDENTIAL)
    assert bearer.effective_scopes(found.scope, found.scopes,
                                   credential=found.credential) == frozenset({RUNNER})
    assert bearer.effective_scopes(found.scope, found.scopes) == frozenset()


# ── FLEET-8: the accounts of a box (§3.14 rules F2 to F4, task 5089) ────────
#
# Mutations (R7), each turns the named test red. ``B`` is
# ``gateway/routes/box_health.py``, ``O`` is ``agent_oauth.py``.
#
# * M8. ``O`` ``box_accounts_ok``: drop the "at most one live" rule.
#   ``test_the_route_refuses_each_bad_account`` and the R8 422 case.
# * M9. ``B`` ``report_box_health``: run ``_SET_ACCOUNTS_SQL`` when the report
#   holds no ``accounts`` too. ``test_a_report_without_accounts_keeps_the_list``.
# * M10. ``gateway/no_echo.py`` ``ERROR_KEYS``: add ``"input"``, so the 422 echoes the body.
#   ``test_the_route_answers_422_for_each_bad_account_and_echoes_nothing``.

ACC_A = "0123456789ab"
ACC_B = "ba9876543210"


def _account(ident: Any, *, live: bool | Any = False, **extra: Any) -> dict[str, Any]:
    """One account item of the wire, as the reporter sends it."""
    return {"id": ident, "provider": "claude", "plan": "Max 20x", "live": live,
            "session_pct": 42.5, "session_resets_at": "2026-12-06T10:00:00+05:30",
            "weekly_pct": 7, "weekly_resets_at": "2026-12-10T00:00:00Z",
            "usage_error": None, **extra}


def _without(key: str) -> dict[str, Any]:
    return {k: v for k, v in _account(ACC_A).items() if k != key}


#: A canary that each refused value holds where it can, so a test sees an echo.
CANARY = "canary-fleet8-7f3e"

#: Each ``accounts`` that the route refuses with 422. The edge refuses each one
#: first, with its schema or with ``agent_oauth.box_accounts_ok``.
BAD_ACCOUNTS: list[Any] = [
    CANARY, [CANARY], [None],
    [_account(f"{i:012x}") for i in range(9)],
    [_account(ACC_A), _account(ACC_A)],
    [_account(ACC_A, live=True), _account(ACC_B, live=True)],
    [_account(f"{CANARY}@example.com")], [_account("0123456789AB")],
    [_account("0123456789a")], [_account("0123456789abc")], [_account("0123456789ab\n")],
    [_account(123456789012)], [_without("id")], [_without("provider")], [_without("live")],
    [{**_account(ACC_A), "token": CANARY}], [{**_account(ACC_A), "email": CANARY}],
    [{**_account(ACC_A), "access_token": CANARY}],
    [_account(ACC_A, session_pct=100.5)], [_account(ACC_A, session_pct=True)],
    # Verifier: a huge whole number raised OverflowError in isfinite (a 500).
    [_account(ACC_A, session_pct=10 ** 400)],
    [_account(ACC_A, weekly_pct="50")], [_account(ACC_A, weekly_pct=-1)],
    [_account(ACC_A, provider="openai")], [_account(ACC_A, provider="Claude")],
    [_account(ACC_A, plan="")], [_account(ACC_A, plan="x" * 41)],
    [_account(ACC_A, plan=f"{CANARY}@example.com")], [_account(ACC_A, plan="Max\n")],
    [_account(ACC_A, live="true")], [_account(ACC_A, live=1)],
    [_account(ACC_A, session_resets_at=CANARY)],
    [_account(ACC_A, weekly_resets_at="2026-13-01T00:00:00Z")],
    [_account(ACC_A, session_resets_at="2026-12-06T10:00:00")],
    [_account(ACC_A, usage_error="Not signed in")], [_account(ACC_A, usage_error=CANARY)],
    # FORGE-W10b: the initial is one lower-case letter or digit, never more.
    [_account(ACC_A, initial="vv")], [_account(ACC_A, initial="V")],
    [_account(ACC_A, initial="@")], [_account(ACC_A, initial="")],
    [_account(ACC_A, initial=f"{CANARY}@example.com")], [_account(ACC_A, initial="v\n")],
    [_account(ACC_A, initial=7)],
]

#: Each ``accounts`` that the route and the edge take.
GOOD_ACCOUNTS: list[list[dict[str, Any]]] = [
    [],
    [_account(ACC_A, live=True), _account(ACC_B)],
    [_account(f"{i:012x}") for i in range(8)],
    [{"id": ACC_A, "provider": "codex", "live": False}],
    [_account(ACC_A, plan=None, session_pct=None, session_resets_at=None, weekly_pct=0,
              weekly_resets_at=None, usage_error="token_expired")],
    [_account(ACC_A, provider="gemini", session_pct=100, weekly_pct=0.5)],
    # FORGE-W10b: a good initial, and null.
    [_account(ACC_A, initial="v", live=True), _account(ACC_B, initial="0")],
    [_account(ACC_A, initial=None)],
]


@pytest.mark.parametrize("bad", BAD_ACCOUNTS)
def test_the_route_refuses_each_bad_account(bad: Any) -> None:
    with pytest.raises(ValidationError):
        box_health.BoxHealthIn.model_validate({"accounts": bad})
    assert not agent_oauth.box_accounts_ok(bad)


@pytest.mark.parametrize("bad", BAD_ACCOUNTS)
def test_the_edge_refuses_each_bad_account_first(bad: Any) -> None:
    with pytest.raises(tools.ToolError):
        args = tools.check_input(tools.REPORT_BOX_HEALTH.input_schema, {"accounts": bad})
        if not agent_oauth.box_accounts_ok(args.get("accounts")):
            raise tools.ToolError(tools.TEXT_BOX_ACCOUNTS_REFUSED)


@pytest.mark.parametrize("good", GOOD_ACCOUNTS)
def test_a_good_account_list_passes_the_edge_and_the_route(good: list[dict[str, Any]]) -> None:
    args = tools.check_input(tools.REPORT_BOX_HEALTH.input_schema, {"accounts": good})
    assert agent_oauth.box_accounts_ok(args.get("accounts"))
    body = box_health.BoxHealthIn.model_validate({"accounts": good})
    assert body.accounts is not None and len(body.accounts) == len(good)


def test_absent_or_null_accounts_mean_unknown() -> None:
    assert box_health.BoxHealthIn.model_validate({}).accounts is None
    assert box_health.BoxHealthIn.model_validate({"accounts": None}).accounts is None
    assert box_health._accounts_of(box_health.BoxHealthIn.model_validate({})) is None


def test_the_route_stores_the_list_sorted_with_the_pinned_keys() -> None:
    body = box_health.BoxHealthIn.model_validate(
        {"accounts": [_account(ACC_B), {"id": ACC_A, "provider": "codex", "live": True}]})
    stored = box_health._accounts_of(body)
    assert [a["id"] for a in stored] == [ACC_A, ACC_B]
    assert all(tuple(a) == agent_oauth.BOX_ACCOUNT_KEYS for a in stored)
    assert stored[0]["plan"] is None and stored[0]["live"] is True
    # A reset time is stored in UTC, as a limit time is.
    assert stored[1]["session_resets_at"] == "2026-12-06T04:30:00+00:00"


def _accounts_migration_path() -> Path:
    """The FLEET-8 migration, found by CONTENT (R1)."""
    found = [
        p for p in sorted(_MIGRATIONS.glob("[0-9]*_*.sql"))
        if "ADD COLUMN IF NOT EXISTS accounts_at" in p.read_text(encoding="utf-8")
    ]
    assert len(found) == 1, [p.name for p in found]
    return found[0]


def test_the_accounts_migration_is_expand_only() -> None:
    """R6: two nullable columns, no default, no backfill, one CHECK NOT VALID
    in a guard, then VALIDATE. The bound is ``BOX_ACCOUNTS_MAX``."""
    sql = _sql_only(_accounts_migration_path().read_text(encoding="utf-8"))
    upper = sql.upper()
    for word in ("RENAME", "TRUNCATE", "DELETE FROM", "UPDATE ", "ALTER COLUMN",
                 "DROP ", "CREATE TABLE", "INSERT ", "POLICY", "GRANT",
                 "ROW LEVEL SECURITY", "DEFAULT"):
        assert word not in upper, word
    assert re.findall(r"ADD COLUMN IF NOT EXISTS (\w+)\s+(\w+)", sql) == [
        ("accounts", "JSONB"), ("accounts_at", "TIMESTAMPTZ")]
    assert re.findall(r"ALTER TABLE\s+(\w+)", sql) == ["agent_box_health"] * 3
    assert "AND conname = 'agent_box_health_accounts'" in sql
    assert sql.count(") NOT VALID;") == 1
    assert "VALIDATE CONSTRAINT agent_box_health_accounts;" in sql
    assert "SET LOCAL lock_timeout = '5s'" in sql
    assert f"jsonb_array_length(accounts) <= {agent_oauth.BOX_ACCOUNTS_MAX}" in sql


async def _accounts_row(world, name: str = "box_a") -> Any:
    with world.admin.connect() as c:
        return c.execute(text(
            "SELECT accounts, accounts_at FROM agent_box_health"
            " WHERE connection_id = CAST(:c AS uuid)"), {"c": world.c[name]}).one()


@_DB_GATE
class TestTheAccounts:
    """FLEET-8 (task 5089). The accounts of a box ride on the heartbeat and
    land on the one machine record. Keyed by the 12-hex hub id."""

    async def test_two_accounts_show_on_the_read_with_the_live_one(self, live):
        _ok(await _call(live, "box_a", accounts=[_account(ACC_B), _account(ACC_A, live=True)]))
        row = _boxes(await _person_get(live, OWNER_A))[live.c["box_a"]]
        assert [a["id"] for a in row["accounts"]] == [ACC_A, ACC_B]
        assert [a["live"] for a in row["accounts"]] == [True, False]
        assert all(tuple(a) == agent_oauth.BOX_ACCOUNT_KEYS for a in row["accounts"])
        assert row["accounts"][0]["session_pct"] == 42.5
        assert row["accounts"][0]["weekly_resets_at"] == "2026-12-10T00:00:00+00:00"
        assert row["accounts_at"]
        out = _ok(await _call(live, "oauth_a", "list_agent_machines"))
        (box,) = out["machines"]
        assert [(a["id"], a["live"]) for a in box["accounts"]] == [(ACC_A, True), (ACC_B, False)]
        assert box["accounts"][0]["plan"] == {"untrusted_text": "Max 20x"}
        assert box["accounts_at"]

    async def test_a_second_org_reads_no_row(self, live):
        _ok(await _call(live, "box_a", accounts=[_account(ACC_A, live=True)]))
        _ok(await _call(live, "box_b", accounts=[_account(ACC_B)]))
        b_rows = _boxes(await _person_get(live, MEMBER_B))
        assert set(b_rows) == {live.c["box_b"]}
        assert [a["id"] for a in b_rows[live.c["box_b"]]["accounts"]] == [ACC_B]
        a_rows = _boxes(await _person_get(live, ADMIN_A))
        assert set(a_rows) == {live.c["box_a"]}
        assert ACC_B not in json.dumps(a_rows)
        out = _ok(await _call(live, "read_b", "list_agent_machines"))
        assert ACC_A not in json.dumps(out)

    async def test_a_report_without_accounts_keeps_the_list(self, live):
        _ok(await _call(live, "box_a", accounts=[_account(ACC_A, live=True)]))
        first = await _accounts_row(live)
        _ok(await _call(live, "box_a", sessions=4))
        kept = await _accounts_row(live)
        assert kept.accounts == first.accounts and kept.accounts_at == first.accounts_at
        r = await _post(live, "box_a", {"sessions": 4, "accounts": None})
        assert r.status_code == 200, r.text
        assert (await _accounts_row(live)).accounts == first.accounts
        _ok(await _call(live, "box_a", accounts=[]))
        cleared = await _accounts_row(live)
        assert cleared.accounts == [] and cleared.accounts_at >= first.accounts_at
        row = _boxes(await _person_get(live, OWNER_A))[live.c["box_a"]]
        assert row["accounts"] == []

    async def test_a_stale_list_reads_null(self, live, monkeypatch):
        """The list counts while ``accounts_at`` is at most
        ``BOX_LIMIT_FRESH_S`` old, as the limits do. ``accounts_at`` shows."""
        _ok(await _call(live, "box_a", accounts=[_account(ACC_A)]))
        at = (await _accounts_row(live)).accounts_at
        monkeypatch.setattr(box_health, "_fixed_now",
                            at + timedelta(seconds=agent_oauth.BOX_LIMIT_FRESH_S))
        row = _boxes(await _person_get(live, OWNER_A))[live.c["box_a"]]
        assert [a["id"] for a in row["accounts"]] == [ACC_A]
        monkeypatch.setattr(box_health, "_fixed_now",
                            at + timedelta(seconds=agent_oauth.BOX_LIMIT_FRESH_S + 1))
        row = _boxes(await _person_get(live, OWNER_A))[live.c["box_a"]]
        assert row["accounts"] is None and row["accounts_at"]

    @pytest.mark.parametrize("bad", BAD_ACCOUNTS)
    async def test_the_route_answers_422_for_each_bad_account_and_echoes_nothing(
            self, live, bad):
        r = await _post(live, "box_a", {"sessions": 1, "accounts": bad})
        assert r.status_code == 422, (bad, r.text)
        assert CANARY not in r.text and "input" not in r.text
        assert _rows(live) == []
        assert _error(await _call(live, "box_a", accounts=bad))
        assert _rows(live) == []

    async def test_the_check_refuses_a_ninth_item(self, live):
        """The CHECK holds the bound too, for a writer that skipped the model."""
        from sqlalchemy.exc import IntegrityError

        nine = json.dumps([_account(f"{i:012x}") for i in range(9)])
        for value in (nine, '{"id": "x"}'):
            with pytest.raises(IntegrityError), live.admin.begin() as c:
                c.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
                          {"t": live.org_a})
                c.execute(text(
                    "INSERT INTO agent_box_health (connection_id, member_email, accounts)"
                    " VALUES (CAST(:c AS uuid), :m, CAST(:a AS jsonb))"),
                    {"c": live.c["box_a"], "m": OWNER_A, "a": value})
        assert _rows(live) == []

    async def test_the_accounts_migration_runs_twice(self, live):
        from tests.unit._tenant_ladder import _exec_file

        def shape() -> list[tuple[Any, ...]]:
            with live.admin.connect() as c:
                return [tuple(r) for r in c.execute(text(
                    "SELECT conname, convalidated FROM pg_constraint"
                    " WHERE conrelid = to_regclass('agent_box_health')"
                    " UNION ALL SELECT column_name, true FROM information_schema.columns"
                    " WHERE table_name = 'agent_box_health' ORDER BY 1")).all()]

        before = shape()
        for name in ("agent_box_health_accounts", "accounts", "accounts_at"):
            assert (name, True) in before, name
        with live.admin.begin() as c:
            _exec_file(c, str(_accounts_migration_path()))
        assert shape() == before


def test_the_edge_keeps_each_account_in_its_shape() -> None:
    """The edge read pins each key. A value out of its shape reads null, an
    item with no good id drops out, and the plan leaves as untrusted text."""
    (box,) = tools.agent_machines({"machines": [{
        "accounts": [
            {**_account(ACC_A, live=True), "token": CANARY, "email": CANARY},
            {**_account(ACC_B), "session_pct": True, "weekly_pct": 101, "plan": 7,
             "provider": "openai", "usage_error": CANARY, "session_resets_at": "soon",
             "live": "yes"},
            {"id": f"{CANARY}@example.com", "provider": "claude", "live": False},
            "x",
        ],
        "accounts_at": "2026-12-06T08:00:00+00:00"}]})["machines"]
    assert CANARY not in json.dumps(box)
    assert [a["id"] for a in box["accounts"]] == [ACC_A, ACC_B]
    assert all(tuple(a) == agent_oauth.BOX_ACCOUNT_KEYS for a in box["accounts"])
    good, bad = box["accounts"]
    assert good["live"] is True and good["plan"] == {"untrusted_text": "Max 20x"}
    assert good["session_pct"] == 42.5 and good["weekly_pct"] == 7
    assert bad == {"id": ACC_B, "provider": None, "plan": None, "live": False,
                   "session_pct": None, "session_resets_at": None, "weekly_pct": None,
                   "weekly_resets_at": "2026-12-10T00:00:00Z", "usage_error": None,
                   "initial": None}
    assert box["accounts_at"] == "2026-12-06T08:00:00+00:00"
    (empty,) = tools.agent_machines({"machines": [{}]})["machines"]
    assert empty["accounts"] is None and empty["accounts_at"] is None


# ── FORGE-W10b: the initial and the person-only gate (task 6154) ────────────
#
# Owner, answer c6f2201f (2026-12-13): "person_only". Only the person of a
# machine reads the ``initial`` of its accounts, with no flag. While
# ``AGENT_ACCOUNT_PRIVACY_ORGS`` holds the org, only that person also reads
# its ``accounts``, ``accounts_at``, the names ``from`` and ``to`` of
# ``last_switch`` and ``account_masked`` of each ``limits`` item. An admin
# (``data:org:read``) still sees the machine and its stop state. Mutations
# (R7), each turns the named test red. ``B`` is
# ``gateway/routes/box_health.py``.
#
# * M11. ``B`` ``list_agent_machines``: drop the call of ``_person_only``.
#   ``test_flag_on_an_admin_reads_only_own_accounts``.
# * M12. ``B``: apply ``_person_only`` with the flag off (``if True``).
#   ``test_flag_off_an_admin_reads_every_account``.
# * M13. ``B``: key the gate on request input (a query or a header) and not
#   on the session address. ``test_a_query_cannot_name_the_person``.
# * M14. ``agent_oauth.account_privacy_allowed`` reads another field, or
#   answers true for an org that is not listed. ``test_the_privacy_flag_reader``.
# * M15. ``B`` ``list_agent_machines``: drop the call of ``_no_initial`` (the
#   rule with no flag). ``test_flag_off_an_admin_reads_every_account``.
# * M16. ``B`` ``_person_only``: drop the blank of ``last_switch`` or of
#   ``limits``. ``test_flag_on_an_admin_reads_only_own_accounts``.


def test_the_privacy_flag_reader(monkeypatch) -> None:
    from acb_common.env_guard import is_platform_env
    from acb_common.flag_registry import FlagRegistry
    from gateway import flag_reload as fr

    org = str(uuid.uuid4())
    assert FlagRegistry.model_fields["agent_account_privacy_orgs"].default == ""
    assert fr.reloadable("AGENT_ACCOUNT_PRIVACY_ORGS")
    assert is_platform_env("AGENT_ACCOUNT_PRIVACY_ORGS")
    assert "\nAGENT_ACCOUNT_PRIVACY_ORGS=\n" in (_REPO / ".env.example").read_text(
        encoding="utf-8")
    monkeypatch.setattr(get_settings(), "agent_account_privacy_orgs", "")
    assert not agent_oauth.account_privacy_allowed(org)
    monkeypatch.setattr(get_settings(), "agent_account_privacy_orgs", f"x, {org.upper()}")
    assert agent_oauth.account_privacy_allowed(org)
    assert not agent_oauth.account_privacy_allowed(str(uuid.uuid4()))
    monkeypatch.setattr(get_settings(), "agent_account_privacy_orgs", "*")
    assert agent_oauth.account_privacy_allowed(org)
    assert not agent_oauth.account_privacy_allowed(None)


#: FORGE-W10b. The labels of the two machines, so a FLEET-9 switch record
#: joins each one, and the masked names of each switch and limit.
_PRIVACY_BOXES = {"box_a": (OWNER_A, "owner-pc", "o***@example.com", "p***@example.com"),
                  "box_admin_a": (ADMIN_A, "admin-pc", "a***@example.com", "b***@example.com")}
_privacy_numbers = iter(range(960_000, 970_000))


def _seed_switch(world, member: str, label: str, source: str, target: str) -> dict[str, str]:
    """One FLEET-9 switch record of *member* on the machine *label*: a task,
    an ended task run, and its child of kind ``account_switch``, as
    ``report_job`` stores one (``test_agent_switch_index_r8._seed``). The
    admin writes it in org A. Returns the ids, for the clean-up."""
    org = world.org_a
    ids = {"project": str(uuid.uuid4()), "status": str(uuid.uuid4()),
           "task": str(uuid.uuid4())}
    with world.admin.begin() as c:
        c.execute(text(
            "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses)"
            " VALUES (CAST(:id AS uuid), CAST(:o AS uuid), 'switch', :e, true)"),
            {"id": ids["project"], "o": org, "e": member})
        c.execute(text(
            "INSERT INTO pm_task_statuses (id, organization_id, project_id, name, category,"
            " position) VALUES (CAST(:id AS uuid), CAST(:o AS uuid), CAST(:p AS uuid),"
            " 'To do', 'todo', 10)"), {"id": ids["status"], "o": org, "p": ids["project"]})
        c.execute(text(
            "INSERT INTO pm_tasks (id, organization_id, project_id, root_project_id,"
            " task_number, status_id, title, created_by) VALUES (CAST(:id AS uuid),"
            " CAST(:o AS uuid), CAST(:p AS uuid), CAST(:p AS uuid), :n, CAST(:s AS uuid),"
            " 'Switch the account', :e)"),
            {"id": ids["task"], "o": org, "p": ids["project"], "n": next(_privacy_numbers),
             "s": ids["status"], "e": member})
        ids["parent"] = str(c.execute(text(
            "INSERT INTO pm_agent_runs (organization_id, task_id, member_email, client_via,"
            " status, started_by, ended_at) VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :m,"
            " 'mcp:claude-code', 'completed', :m, now() - interval '2 minutes')"
            " RETURNING id"), {"o": org, "t": ids["task"], "m": member}).scalar_one())
        c.execute(text(
            "INSERT INTO pm_agent_runs (organization_id, member_email, client_via, status,"
            " started_by, ended_at, kind, parent_run_id, job_kind, agent_label,"
            " switch_box, switch_from, switch_to, switch_test) VALUES (CAST(:o AS uuid),"
            " :m, 'mcp:claude-code', 'completed', :m, now() - interval '1 minute', 'child',"
            " CAST(:p AS uuid), 'account_switch', 'switch', :box, :src, :dst, 'passed')"),
            {"o": org, "m": member, "p": ids["parent"], "box": label, "src": source,
             "dst": target})
    return ids


def _seed_limit(world, name: str, masked: str) -> None:
    """One fresh open limit on the machine *name*, written by the admin, as
    ``test_agent_limit_alerts_r8`` writes a stored limit."""
    with world.admin.begin() as c:
        c.execute(text(
            "UPDATE agent_box_health SET limits = CAST(:l AS jsonb), limits_at = now()"
            " WHERE connection_id = CAST(:c AS uuid)"),
            {"c": world.c[name], "l": json.dumps([{
                "kind": "signed_out", "since": "2026-12-13T05:00:00Z", "resets_at": None,
                "account_masked": masked, "lanes": ["lane-1"], "sign_in": ["claude"]}])})


@pytest.fixture
async def two_accounts(live, monkeypatch):
    """A box of OWNER_A and a box of ADMIN_A in org A, each with a label and a
    stored account list, written by the real route through the edge. Each
    box also holds a FLEET-9 switch record and a fresh LIMIT-1b limit, each
    with masked names, and the limits flag is on."""
    seeded = []
    for name, ident, initial in (("box_a", ACC_A, "o"), ("box_admin_a", ACC_B, "a")):
        member, label, source, target = _PRIVACY_BOXES[name]
        _ok(await _call(live, name, host_label=label,
                        accounts=[_account(ident, live=True, initial=initial)]))
        _seed_limit(live, name, source)
        seeded.append(_seed_switch(live, member, label, source, target))
    monkeypatch.setattr(get_settings(), "agent_limit_alerts_orgs", "*")
    yield live
    with live.admin.begin() as c:
        for ids in seeded:
            c.execute(text("DELETE FROM pm_agent_runs WHERE parent_run_id = CAST(:p AS uuid)"),
                      {"p": ids["parent"]})
            c.execute(text("DELETE FROM pm_agent_runs WHERE id = CAST(:p AS uuid)"),
                      {"p": ids["parent"]})
            c.execute(text("DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)"), {"t": ids["task"]})
            c.execute(text("DELETE FROM pm_task_statuses WHERE id = CAST(:s AS uuid)"),
                      {"s": ids["status"]})
            c.execute(text("DELETE FROM pm_projects WHERE id = CAST(:p AS uuid)"),
                      {"p": ids["project"]})


def _no_initial(row: dict[str, Any]) -> dict[str, Any]:
    """*row* with ``initial`` null in each account item, the only change that
    the rule with no flag makes."""
    return {**row, "accounts": [{**a, "initial": None} for a in row["accounts"]]}


def _named(row: dict[str, Any], source: str, target: str) -> None:
    """*row* holds its switch record and its limit, each with its names."""
    assert row["last_switch"]["from"] == source and row["last_switch"]["to"] == target
    assert row["last_switch"]["state"] == "passed" and row["last_switch"]["test"] == "passed"
    assert [(lim["kind"], lim["account_masked"]) for lim in row["limits"]] == [
        ("signed_out", source)]


@_DB_GATE
class TestTheAccountPrivacy:
    """FORGE-W10b. The gate on the real route, two members, one machine each."""

    async def test_the_initial_rides_the_report_to_the_read(self, two_accounts, monkeypatch):
        live = two_accounts
        monkeypatch.setattr(get_settings(), "agent_account_privacy_orgs", "")
        row = _boxes(await _person_get(live, OWNER_A))[live.c["box_a"]]
        assert row["accounts"][0]["initial"] == "o"
        assert tuple(row["accounts"][0]) == agent_oauth.BOX_ACCOUNT_KEYS
        stored = await _accounts_row(live)
        assert stored.accounts[0]["initial"] == "o"
        out = _ok(await _call(live, "oauth_a", "list_agent_machines"))
        assert out["machines"][0]["accounts"][0]["initial"] == "o"

    async def test_flag_off_an_admin_reads_every_account(self, two_accounts, monkeypatch):
        """Flag off: the admin reads each key of the other row as its person
        reads it, the switch and limit names too, EXCEPT ``initial``, which is
        null. The admin's own row keeps its initial."""
        live = two_accounts
        monkeypatch.setattr(get_settings(), "agent_account_privacy_orgs", "")
        rows = _boxes(await _person_get(live, ADMIN_A))
        assert set(rows) == {live.c["box_a"], live.c["box_admin_a"]}
        other, own = rows[live.c["box_a"]], rows[live.c["box_admin_a"]]
        person = _boxes(await _person_get(live, OWNER_A))[live.c["box_a"]]
        assert person["accounts"][0]["initial"] == "o"
        assert other == _no_initial(person)
        assert [a["id"] for a in other["accounts"]] == [ACC_A]
        assert other["accounts"][0]["initial"] is None and other["accounts_at"]
        _named(other, *_PRIVACY_BOXES["box_a"][2:])
        assert [(a["id"], a["initial"]) for a in own["accounts"]] == [(ACC_B, "a")]
        _named(own, *_PRIVACY_BOXES["box_admin_a"][2:])
        # The edge tool reads the same route, so it gets the same answer.
        out = _ok(await _call(live, "read_admin_a", "list_agent_machines"))
        assert {m["connection_id"]: [(a["id"], a["initial"]) for a in m["accounts"]]
                for m in out["machines"]} == {
            live.c["box_a"]: [(ACC_A, None)], live.c["box_admin_a"]: [(ACC_B, "a")]}

    async def test_flag_on_an_admin_reads_only_own_accounts(self, two_accounts, monkeypatch):
        live = two_accounts
        monkeypatch.setattr(get_settings(), "agent_account_privacy_orgs", "")
        off = _boxes(await _person_get(live, ADMIN_A))
        own_off = off[live.c["box_admin_a"]]
        monkeypatch.setattr(get_settings(), "agent_account_privacy_orgs", live.org_a)
        rows = _boxes(await _person_get(live, ADMIN_A))
        assert set(rows) == {live.c["box_a"], live.c["box_admin_a"]}
        other, own = rows[live.c["box_a"]], rows[live.c["box_admin_a"]]
        assert other["accounts"] is None and other["accounts_at"] is None
        # FORGE-W10c: the page can say "Private". Only a hidden list has the key.
        assert other["accounts_hidden"] is True
        assert "accounts_hidden" not in own and "accounts_hidden" not in own_off
        # The names of the switch and of the limit go, and the stop state stays.
        assert other["last_switch"] == {**off[live.c["box_a"]]["last_switch"],
                                        "from": None, "to": None}
        assert other["last_switch"]["state"] == "passed" and other["last_switch"]["at"]
        assert other["limits"] == [{**lim, "account_masked": None}
                                   for lim in off[live.c["box_a"]]["limits"]]
        assert [lim["kind"] for lim in other["limits"]] == ["signed_out"]
        assert ACC_A not in json.dumps(rows)
        for masked in _PRIVACY_BOXES["box_a"][2:]:
            assert masked not in json.dumps(other)
        # The own row of the admin does not change.
        assert own == own_off
        assert [a["id"] for a in own["accounts"]] == [ACC_B] and own["accounts_at"]
        _named(own, *_PRIVACY_BOXES["box_admin_a"][2:])
        # The machine stays for the admin: each other key of the row.
        gated = ("accounts", "accounts_at", "accounts_hidden", "last_switch", "limits")
        keep = {k: v for k, v in off[live.c["box_a"]].items() if k not in gated}
        assert {k: v for k, v in other.items() if k not in gated} == keep
        # The edge tool reads the same route, so it gets the same answer.
        out = _ok(await _call(live, "read_admin_a", "list_agent_machines"))
        by = {m["connection_id"]: m for m in out["machines"]}
        edge = by[live.c["box_a"]]
        assert edge["accounts"] is None and edge["accounts_at"] is None
        assert edge["last_switch"]["from"] is None and edge["last_switch"]["to"] is None
        assert edge["last_switch"]["state"] == "passed"
        assert [(lim["kind"], lim["account_masked"]) for lim in edge["limits"]] == [
            ("signed_out", None)]
        assert [a["id"] for a in by[live.c["box_admin_a"]]["accounts"]] == [ACC_B]
        # The person of the other machine still reads each own name.
        mine = _boxes(await _person_get(live, OWNER_A))[live.c["box_a"]]
        assert [(a["id"], a["initial"]) for a in mine["accounts"]] == [(ACC_A, "o")]
        _named(mine, *_PRIVACY_BOXES["box_a"][2:])
        # A flag of another org does not change the read of org A.
        monkeypatch.setattr(get_settings(), "agent_account_privacy_orgs", live.org_b)
        again = _boxes(await _person_get(live, ADMIN_A))
        assert again == off

    async def test_a_query_cannot_name_the_person(self, two_accounts, monkeypatch):
        """R5: the gate reads the session address only. A query that names the
        other person changes nothing."""
        live = two_accounts
        monkeypatch.setattr(get_settings(), "agent_account_privacy_orgs", "*")
        path = f"{MACHINES}?member_email={OWNER_A}&me={OWNER_A}&email={OWNER_A}"
        rows = _boxes(await _person_get(live, ADMIN_A, path))
        assert rows[live.c["box_a"]]["accounts"] is None
        assert rows[live.c["box_a"]]["last_switch"]["to"] is None
        assert [a["id"] for a in rows[live.c["box_admin_a"]]["accounts"]] == [ACC_B]
