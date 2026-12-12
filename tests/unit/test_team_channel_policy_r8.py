"""FO-43b — the policy store of a team channel and its admin API (task 5512).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 FO-43b and
§19.1b, and ``project-docs/specs/front_office_apps.md`` §2.7 rules 1 and 2.
Code: ``gateway/team_channels/policy.py``, ``group_read.py``, ``flags.py``,
``routes/admin/team_channel_policy.py`` and the channel case of
``routes/admin/_common.assert_group_rule_gate``. Migration 649, found by
CONTENT and never by number (R1).

Two halves.

* **Hermetic** (no database): the migration text, the body checks, the
  title map, the flag reader and the structure of the package.
* **R8** (a REAL Postgres): the phase-4 catalog of
  ``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS role.
  ``tenant_engine_scope`` points ``acb_common.db`` at that role, so each
  route runs through ``tenant_session`` under FORCE RLS, on asyncpg. Org B is
  the second org.

Each done-when of the FO-43b block has a test named ``test_dw<N>_...``.
Done-when 15 is the green run of ``test_integration_access_r8.py`` and
``test_integration_access_rules.py``. Done-when 16 is
``test_tenant_coverage.py``. Done-when 18 is ``test_flag_registry.py``.

Mutation table (R7). Each row names a mutation and a test that it breaks.
The column "Run" says if the build ran the mutation on 2026-12-07.

| # | Mutation | Test that fails | Run |
|---|---|---|---|
| M1 | The migration and phase 4 drop FORCE and the policy | ``test_the_table_holds_force_rls_with_a_two_sided_policy``, ``test_a_policy_of_another_orgs_channel_is_refused`` | no |
| M2 | The policy FK names ``channel_id`` only, not the org | ``test_a_policy_of_another_orgs_channel_is_refused`` | no |
| M3 | ``check_group_subject`` lets ``org`` or an email pass | ``test_a_subject_that_is_not_a_group_fails_the_check[org]`` and ``[a@x.test]``. The API still gives 422, because the lock finds no group | yes |
| M4 | ``save_policy`` skips the lock of the group row | ``test_dw14_a_save_that_holds_the_group_lock_makes_a_delete_wait``, ``test_dw14_a_save_that_holds_the_group_lock_makes_a_member_write_wait`` | yes |
| M4b | ``save_policy`` locks with ``member`` (FOR SHARE), not ``save`` (A11) | ``test_dw14_a_save_that_holds_the_group_lock_makes_a_member_write_wait`` | yes |
| M5 | ``_check_limit_a`` skips the project check | ``test_dw6_a_project_that_the_group_cannot_read_is_refused``, ``test_dw8_data_org_read_of_a_member_does_not_widen_the_group`` | yes |
| M6 | ``bound_group_read`` builds ``Visibility(unrestricted=True)`` | ``test_dw8_data_org_read_of_a_member_does_not_widen_the_group``, ``test_dw6_a_project_that_the_group_cannot_read_is_refused`` | yes |
| M7 | ``_crm_admits`` reads ``groups`` as ``everyone`` | ``test_dw7_a_crm_kind_needs_the_crm_access_of_the_group`` | yes |
| M8 | ``_active_channel`` accepts an ``archived`` channel | ``test_dw11_an_archived_channel_and_an_org_off_the_flag_get_404`` | yes |
| M8b | The PUT skips ``_active_channel``, so a channel of org A is no 404 for org B | ``test_dw10_an_admin_of_org_b_reaches_no_policy_of_org_a`` | yes |
| M9 | The gate drops the channel case | ``test_dw12_*``, ``test_dw13_*``, both ``test_dw14_*`` | yes |
| M10 | ``_READ_SQL`` drops ``organization_id = <bound org>`` (RLS still hides it, so the org predicate is defence in depth) | none: RLS alone keeps it out. Recorded here so no one reads the gap as a test | no |
| M11 | ``crm_core_fields`` keeps the fields of ``MirrorFields`` | ``test_dw17_a_custom_field_is_refused``, ``test_dw17_a_save_with_a_custom_field_is_refused`` | yes |
| M12 | ``ACTIONS`` gains a second name, or ``check_actions`` drops the app check of ``ACTION_APPS`` (FO-43c-2a: ``create_task`` is the one name, and it needs ``projects``) | ``test_dw5_any_action_is_refused``, ``test_dw5_a_save_with_an_action_is_refused`` | yes, 2026-12-11 |
| V3 | ``_GROUP_ORG_SQL`` drops ``organization_id = <bound org>`` (a role that bypasses RLS reads every company) | ``test_v3_the_group_read_names_the_bound_org_and_not_a_twin_of_org_b`` | yes |
| V4 | ``_GROUP_LOCK_SQL`` drops ``organization_id = <bound org>`` (a role that bypasses RLS reads every company) | ``test_v4_the_group_lock_takes_the_row_of_the_bound_org_only`` | yes |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_channel_policy_r8.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import ast
import asyncio
import json
import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.team_channels", reason="gateway not installed")

import httpx
from gateway.team_channels.policy import (
    ACTIONS,
    CRM_KINDS,
    GROUP_LOCKS,
    TITLE_FIELDS,
    PolicyError,
    check_actions,
    check_group_subject,
    check_scope,
    crm_core_fields,
)
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import HARNESS_POLICY, tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
_PACKAGE = _ROOT / "apps" / "services" / "gateway" / "gateway" / "team_channels"
_ROUTE = (_ROOT / "apps" / "services" / "gateway" / "gateway" / "routes" / "admin"
          / "team_channel_policy.py")
_TABLE = "team_channel_policies"
TAG = uuid.uuid4().hex[:8]
GROUP = f"sales{TAG}"
EMPTY = f"empty{TAG}"
MAKER = "maker@policy-r8.test"


def _migration() -> Path:
    """The FO-43b migration, found by CONTENT and never by number (R1)."""
    hits = [
        p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
        if f"CREATE TABLE IF NOT EXISTS {_TABLE} (" in p.read_text(encoding="utf-8")
    ]
    assert len(hits) == 1, f"expected one FO-43b migration, found {hits}"
    return hits[0]


# ── Hermetic: the migration ────────────────────────────────────────────────

def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence when the
    database gate is off (CIV-33c-2)."""
    assert "tests/unit/test_team_channel_policy_r8.py" in r8_lists.must_run()


def test_the_migration_scopes_the_table_to_the_tenant() -> None:
    sql = _migration().read_text(encoding="utf-8")
    assert "SET lock_timeout" in sql
    assert "REFERENCES organization (id) ON DELETE CASCADE" in sql
    assert "DEFAULT current_setting('app.tenant_id', true)::uuid" in sql
    assert f"ALTER TABLE {_TABLE} FORCE  ROW LEVEL SECURITY;" in sql
    assert f"CREATE POLICY {_TABLE}_tenant_isolation ON {_TABLE}" in sql
    assert sql.count("WITH CHECK (organization_id = NULLIF(") == 1
    phase4 = (_ROOT / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8")
    assert f"ALTER TABLE {_TABLE} FORCE  ROW LEVEL SECURITY;" in phase4
    assert f"CREATE POLICY {_TABLE}_tenant_isolation ON {_TABLE}" in phase4


def test_a_policy_names_its_channel_with_the_org() -> None:
    """The FK holds the org, so a policy can name a channel of its own org
    only. A foreign key check skips RLS (as in 647)."""
    sql = _migration().read_text(encoding="utf-8")
    assert re.search(
        r"FOREIGN KEY \(organization_id, channel_id\)\s+"
        r"REFERENCES team_channels \(organization_id, id\) ON DELETE CASCADE", sql)
    assert re.search(r"PRIMARY KEY \(organization_id, channel_id\)", sql)
    assert "CHECK (group_subject LIKE 'group:_%')" in sql
    assert "CHECK (jsonb_typeof(scope) = 'object')" in sql


# ── Hermetic: the body checks ───────────────────────────────────────────────

@pytest.mark.parametrize("raw", ["org", "a@x.test", "group:", "group:   ", "", "sales", 7])
def test_a_subject_that_is_not_a_group_fails_the_check(raw: Any) -> None:
    with pytest.raises(PolicyError):
        check_group_subject(raw)


def test_a_group_subject_is_folded() -> None:
    assert check_group_subject(" group:Sales ") == "group:sales"


_BAD_SCOPES: dict[str, Any] = {
    "not_an_object": [],
    "unknown_key": {"apps": [], "org": "x"},
    "apps_not_a_list": {"apps": "crm"},
    "apps_not_strings": {"apps": [1]},
    "unknown_app": {"apps": ["mail"]},
    "projects_without_the_app": {"projects": [str(uuid.uuid4())]},
    "a_project_that_is_no_uuid": {"apps": ["projects"], "projects": ["p-1"]},
    "kinds_without_the_app": {"crm_kinds": ["deals"]},
    "unknown_kind": {"apps": ["crm"], "crm_kinds": ["tickets"]},
    "fields_not_an_object": {"apps": ["crm"], "crm_kinds": ["deals"], "fields": []},
    "fields_of_a_kind_not_named": {"apps": ["crm"], "crm_kinds": ["deals"],
                                   "fields": {"leads": ["lead_name"]}},
    "unknown_field": {"apps": ["crm"], "crm_kinds": ["deals"], "fields": {"deals": ["nope"]}},
    "a_projected_field": {"apps": ["crm"], "crm_kinds": ["deals"],
                          "fields": {"deals": ["organization_name"]}},
    "a_mirror_field": {"apps": ["crm"], "crm_kinds": ["deals"], "fields": {"deals": ["ext_id"]}},
    "more_than_200": {"apps": ["projects"],
                      "projects": [str(uuid.uuid4()) for _ in range(201)]},
}


@pytest.mark.parametrize("case", sorted(_BAD_SCOPES))
def test_each_bad_scope_fails_the_check(case: str) -> None:
    with pytest.raises(PolicyError):
        check_scope(_BAD_SCOPES[case])


def test_a_good_scope_passes_and_is_stored_clean() -> None:
    pid = str(uuid.uuid4())
    assert check_scope({}) == {}
    assert check_scope({
        "apps": ["crm", "projects", "crm"],
        "projects": [pid.upper(), pid],
        "crm_kinds": ["deals", "leads"],
        "fields": {"deals": ["amount", "name"], "leads": ["organization_name"]},
    }) == {
        "apps": ["crm", "projects"],
        "projects": [pid],
        "crm_kinds": ["deals", "leads"],
        "fields": {"deals": ["amount", "name"], "leads": ["organization_name"]},
    }


def test_dw5_any_action_is_refused() -> None:
    """A2 and Q-F (FO-43c-2a): the closed list holds ``create_task`` only. Any
    other value is a 422, and ``create_task`` needs ``projects`` in
    ``scope.apps``. The name of the test stays from FO-43b."""
    assert ACTIONS == ("create_task",)
    assert check_actions([]) == []
    for bad in (["post"], ["update_task"], ["create_task", "post"], "post", [1]):
        with pytest.raises(PolicyError):
            check_actions(bad, {"apps": ["projects"]})
    for scope in (None, {}, {"apps": ["crm"]}, {"apps": "projects"}):
        with pytest.raises(PolicyError, match="projects"):
            check_actions(["create_task"], scope)
    assert check_actions(["create_task", "create_task"], {"apps": ["projects"]}) == [
        "create_task"]


def test_dw17_a_custom_field_is_refused() -> None:
    """A9: ``custom`` is a field of ``MirrorFields``, not a core field."""
    with pytest.raises(PolicyError, match="core field"):
        check_scope({"apps": ["crm"], "crm_kinds": ["deals"], "fields": {"deals": ["custom"]}})
    for kind in CRM_KINDS:
        core = crm_core_fields(kind)
        assert "custom" not in core and not any(f.startswith("ext_") for f in core)


def test_the_kinds_are_the_crm_entities_and_each_title_is_a_core_field() -> None:
    from gateway.routes.crm.core import ENTITIES

    assert set(CRM_KINDS) == set(ENTITIES)
    assert set(TITLE_FIELDS) == set(CRM_KINDS)
    for kind, names in TITLE_FIELDS.items():
        assert set(names) <= crm_core_fields(kind), kind
    assert "organization_name" not in crm_core_fields("deals"), "projected on a deal"
    assert "organization_name" in crm_core_fields("leads"), "a column of a lead"


def test_the_save_lock_waits_for_each_lock_of_the_gate() -> None:
    """A11: two FOR SHARE locks do not wait for each other, so the save takes
    FOR NO KEY UPDATE."""
    assert GROUP_LOCKS == {"save": " FOR NO KEY UPDATE", "member": " FOR SHARE",
                           "delete": " FOR UPDATE"}


# ── Hermetic: the flag and the structure ───────────────────────────────────

def test_the_flag_reader_is_off_by_default_and_reads_a_fault_as_off(monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.team_channels import flags

    org = str(uuid.uuid4())
    monkeypatch.setattr(get_settings(), "team_channels_orgs", "", raising=False)
    assert not flags.team_channels_allowed(org)
    monkeypatch.setattr(get_settings(), "team_channels_orgs", f" {org.upper()} ,x",
                        raising=False)
    assert flags.team_channels_allowed(org)
    assert not flags.team_channels_allowed(None)
    assert not flags.team_channels_allowed(str(uuid.uuid4()))
    monkeypatch.setattr(get_settings(), "team_channels_orgs", "*", raising=False)
    assert flags.team_channels_allowed(org)

    import acb_common

    def _boom() -> Any:
        raise RuntimeError("settings fault")

    monkeypatch.setattr(acb_common, "get_settings", _boom)
    assert not flags.team_channels_allowed(org), "a fault reads as off"


_NO_CONNECTION_CALLS = {
    "get_db", "tenant_session", "get_session_factory", "get_engine",
    "create_engine", "create_async_engine", "connect",
}


def test_the_package_opens_no_connection_and_takes_no_org_argument() -> None:
    """R5 and A10: each function runs in the caller's session, and no
    function of the new modules takes an org."""
    for name in ("policy.py", "group_read.py", "flags.py"):
        path = _PACKAGE / name
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mod = getattr(node, "module", None) or ""
                assert not mod.startswith(("acb_common.db", "gateway.db", "redis")), path
            if isinstance(node, ast.Call):
                fn = node.func
                called = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                assert called not in _NO_CONNECTION_CALLS, f"{name} calls {called}"
            if isinstance(node, ast.AsyncFunctionDef) and name != "flags.py":
                args = [a.arg for a in node.args.args + node.args.kwonlyargs]
                assert not any("org" in a for a in args), f"{name}:{node.name} takes {args}"


def _names(path: Path) -> set[str]:
    """Each name that the code of *path* imports, calls or reads."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            out.add(node.id)
        elif isinstance(node, ast.Attribute):
            out.add(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            out.update(a.name.rsplit(".", 1)[-1] for a in node.names)
    return out


def test_the_group_read_reads_no_member_and_no_session_access() -> None:
    """D-CHT-2: the read never calls the resolvers of a member."""
    for name in ("group_read.py", "policy.py"):
        names = _names(_PACKAGE / name)
        assert not names & {"resolve_session_access", "resolve_visibility", "resolve_access"}
    src = (_PACKAGE / "group_read.py").read_text(encoding="utf-8")
    assert "unrestricted=False" in src and "org_group_member" not in src


def test_the_route_module_holds_no_sql_and_takes_no_org() -> None:
    """The package is the one writer of the table (R5)."""
    src = _ROUTE.read_text(encoding="utf-8")
    assert "team_channel_policies" not in src.split('"""', 2)[2]
    assert "text(" not in src
    for word in ("organization_id: str", "org_id: str", "Query("):
        assert word not in src


def test_each_route_carries_the_flag_dependency() -> None:
    from gateway.routes.admin import router
    from gateway.routes.admin.team_channel_policy import require_team_channels_flag

    found = {}
    for route in router.routes:
        if getattr(route, "path", "") == "/admin/team-channels/{channel_id}/policy":
            for method in route.methods:
                found[method] = [d.dependency for d in route.dependencies]
    assert set(found) == {"GET", "PUT", "DELETE"}
    assert all(deps == [require_team_channels_flag] for deps in found.values())


# ── R8: the fixtures ────────────────────────────────────────────────────────

def _admin_sql(p: Any, org: str, sql: str, **params: Any) -> Any:
    """A seed write as the owner, bound to *org* first. The owner of a
    managed database is not BYPASSRLS, so the bind keeps the seed honest."""
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        result = c.execute(text(sql), {"o": org, **params})
        return result.first() if result.returns_rows else None


def _email(key: str) -> str:
    return f"{key}.{TAG}@policy-r8.test"


def _person(p: Any, org: str, key: str, overrides: tuple[str, ...] = ()) -> str:
    row = _admin_sql(p, org,
                     "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                     "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id::text",
                     e=_email(key))
    for permission in overrides:
        _admin_sql(p, org,
                   "INSERT INTO user_permission_override (user_id, permission, effect, reason, "
                   "set_by, organization_id) VALUES (CAST(:u AS uuid), :perm, 'allow', 'FO-43b R8', "
                   "'seed@policy-r8.test', CAST(:o AS uuid))", u=row[0], perm=permission)
    return row[0]


def _group(p: Any, org: str, slug: str) -> str:
    return _admin_sql(p, org,
                      "INSERT INTO org_group (organization_id, slug, display_name, created_by) "
                      "VALUES (CAST(:o AS uuid), :s, :s, 'seed') RETURNING id::text", s=slug)[0]


def _join_group(p: Any, org: str, gid: str, uid: str) -> None:
    _admin_sql(p, org,
               "INSERT INTO org_group_member (group_id, user_id, role, added_by, organization_id) "
               "VALUES (CAST(:g AS uuid), CAST(:u AS uuid), 'member', 'seed', CAST(:o AS uuid))",
               g=gid, u=uid)


def _project(p: Any, org: str, grant: str | None) -> str:
    pid = str(uuid.uuid4())
    _admin_sql(p, org,
               "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses) "
               "VALUES (CAST(:id AS uuid), CAST(:o AS uuid), 'board', :e, true)",
               id=pid, e=MAKER)
    if grant is not None:
        _admin_sql(p, org,
                   "INSERT INTO pm_project_grants (organization_id, project_id, subject, "
                   "created_by) VALUES (CAST(:o AS uuid), CAST(:pid AS uuid), :s, :e)",
                   pid=pid, s=grant, e=MAKER)
    return pid


def _channel(p: Any, org: str, *, state: str = "active", title: str = "Sales floor") -> str:
    row = _admin_sql(p, org,
                     "INSERT INTO team_channels (organization_id, kind, provider_id, title, "
                     "created_by, state, archived_at) VALUES (CAST(:o AS uuid), "
                     "'whatsapp_group', :g, :t, :m, :st, CASE WHEN :st = 'archived' THEN now() "
                     "END) RETURNING id::text",
                     g=f"grp-{uuid.uuid4().hex}", t=title, m=MAKER, st=state)
    return row[0]


def _crm_access(p: Any, org: str, access: str | None, groups: tuple[str, ...] = ()) -> None:
    if access is None:
        _admin_sql(p, org, "DELETE FROM crm_settings WHERE organization_id = CAST(:o AS uuid)")
        return
    _admin_sql(p, org,
               "INSERT INTO crm_settings (organization_id, access, access_groups) "
               "VALUES (CAST(:o AS uuid), :a, CAST(:g AS text[])) "
               "ON CONFLICT (organization_id) DO UPDATE SET access = EXCLUDED.access, "
               "access_groups = EXCLUDED.access_groups", a=access, g=list(groups))


def _ctx(email: str, org: str, permissions: list[str]) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EXECUTIVE, organization_id=org,
                       access=build_access(permissions))


_FULL = ["admin:members:read", "admin:members:manage", "admin:access:manage"]
_ROSTER = ["admin:members:read", "admin:members:manage"]


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    """Org A: two admins, a group with one member who holds
    ``data:org:read``, an empty group, four projects and three channels.
    Org B: an admin, a group of the same slug and one channel."""
    p = promoted
    a, b = p.org_a, p.org_b
    ids: dict[str, str] = {}
    _person(p, a, "admin")
    _person(p, a, "roster")
    ids["team"] = _person(p, a, "team", ("data:org:read",))
    _person(p, a, "newbie")
    _person(p, b, "adminb")
    ids["gid"] = _group(p, a, GROUP)
    _join_group(p, a, ids["gid"], ids["team"])
    ids["gid_b"] = _group(p, b, GROUP)
    w = SimpleNamespace(
        p=p, a=a, b=b, ids=ids,
        dsn=p.app_url.render_as_string(hide_password=False),
        # The group reads P1 by its grant and P_ORG by the org grant.
        p1=_project(p, a, f"group:{GROUP}"),
        p_org=_project(p, a, "org"),
        # The member reads P2 by an email grant, and P4 only by data:org:read.
        p2=_project(p, a, _email("team")),
        p4=_project(p, a, None),
        p_b=_project(p, b, f"group:{GROUP}"),
        ca=_channel(p, a, title="Sales floor"),
        cx=_channel(p, a, state="archived", title="Old floor"),
        cb=_channel(p, b, title="B floor"),
    )
    yield w
    for org in (a, b):
        with p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("DELETE FROM team_channels WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM pm_projects WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM crm_settings WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})
            c.execute(text("DELETE FROM org_group WHERE slug LIKE :t"), {"t": f"%{TAG}"})
            c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": f"%.{TAG}@%"})


@pytest.fixture
def ns(world, monkeypatch):
    """The flag on for both orgs, the audit captured, and a clean slate:
    no policy row and no CRM settings row in either org."""
    from acb_common import get_settings
    from gateway.routes.admin import team_channel_policy as routes

    monkeypatch.setattr(get_settings(), "team_channels_orgs", f"{world.a},{world.b}",
                        raising=False)
    world.audit = []
    monkeypatch.setattr(routes, "record_admin_change",
                        lambda *a, **k: world.audit.append((*a, k)))
    _clean(world)
    yield world
    _clean(world)


def _clean(w: Any) -> None:
    for org in (w.a, w.b):
        _admin_sql(w.p, org, f"DELETE FROM {_TABLE} WHERE organization_id = CAST(:o AS uuid)")
        _crm_access(w.p, org, None)
    _admin_sql(w.p, w.a, "UPDATE team_channels SET state = 'active', archived_at = NULL "
                         "WHERE id = CAST(:c AS uuid)", c=w.ca)


def _rows(w: Any, org: str) -> list[tuple[Any, ...]]:
    with w.p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        return [tuple(r) for r in c.execute(text(
            f"SELECT organization_id::text, channel_id::text, group_subject, scope, actions "
            f"FROM {_TABLE} WHERE organization_id = CAST(:o AS uuid) ORDER BY channel_id"),
            {"o": org}).all()]


def _app(user: Any, org: str) -> Any:
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant
    from fastapi import FastAPI
    from gateway.routes.admin import router

    async def _caller() -> Any:
        bind_tenant(org)
        return user

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = _caller
    return app


async def _http(user: Any, org: str, method: str, path: str, body: Any = None) -> httpx.Response:
    """One call of the admin router, inside a ``tenant_engine_scope`` that the
    caller holds."""
    from acb_common.db import clear_tenant, release_tenant

    scope = clear_tenant()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=_app(user, org)),
                                     base_url="http://gateway.test") as client:
            return await client.request(method, path, json=body)
    finally:
        release_tenant(scope)


async def _call(w: Any, method: str, channel: str, body: Any = None, *, who: str = "admin",
                org: str | None = None, permissions: list[str] | None = None) -> httpx.Response:
    org = org or w.a
    user = _ctx(_email(who), org, permissions if permissions is not None else _FULL)
    async with tenant_engine_scope(w.dsn):
        return await _http(user, org, method, f"/admin/team-channels/{channel}/policy", body)


def _body(scope: Any = None, *, subject: str = f"group:{GROUP}", actions: Any = None) -> dict:
    out: dict[str, Any] = {"group_subject": subject, "scope": {} if scope is None else scope}
    if actions is not None:
        out["actions"] = actions
    return out


# ── R8: the catalog ─────────────────────────────────────────────────────────

def _catalog(admin_engine: Any) -> dict[str, Any]:
    with admin_engine.connect() as c:
        return {
            "rls": tuple(c.execute(text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE oid = to_regclass(:t)"), {"t": _TABLE}).one()),
            "columns": c.execute(text(
                "SELECT column_name, data_type, is_nullable, column_default "
                "FROM information_schema.columns WHERE table_name = :t "
                "ORDER BY column_name"), {"t": _TABLE}).all(),
            "indexes": c.execute(text(
                "SELECT indexname, indexdef FROM pg_indexes "
                "WHERE tablename = :t ORDER BY indexname"), {"t": _TABLE}).all(),
            "constraints": c.execute(text(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conrelid = to_regclass(:t) ORDER BY conname"), {"t": _TABLE}).all(),
            "policies": c.execute(text(
                "SELECT policyname, qual, with_check FROM pg_policies "
                "WHERE tablename = :t AND policyname <> :h ORDER BY policyname"),
                {"t": _TABLE, "h": HARNESS_POLICY}).all(),
        }


@_DB_GATE
def test_the_table_holds_force_rls_with_a_two_sided_policy(promoted) -> None:  # noqa: F811
    cat = _catalog(promoted.admin_engine)
    assert cat["rls"] == (True, True)
    (name, qual, check), = cat["policies"]
    assert name == f"{_TABLE}_tenant_isolation"
    assert "app.tenant_id" in qual and "app.tenant_id" in check


@_DB_GATE
def test_a_second_run_of_the_migration_changes_nothing(promoted) -> None:  # noqa: F811
    before = _catalog(promoted.admin_engine)
    with promoted.admin_engine.connect() as c:
        with c.connection.dbapi_connection.cursor() as cur:
            cur.execute(_migration().read_text(encoding="utf-8"))
        c.connection.dbapi_connection.commit()
    assert _catalog(promoted.admin_engine) == before


@_DB_GATE
async def test_a_policy_of_another_orgs_channel_is_refused(ns, app_engine) -> None:  # noqa: F811
    """The composite key: a session of org B cannot bind org A's channel,
    although a FK check skips RLS. An unbound session reads no row."""
    from acb_common.db import tenant_session

    async def _insert() -> None:
        async with tenant_engine_scope(ns.dsn), tenant_session(ns.b) as db:
            await db.execute(text(
                f"INSERT INTO {_TABLE} (channel_id, group_subject, updated_by) "
                "VALUES (CAST(:c AS uuid), :s, 'x@y.test')"),
                {"c": ns.ca, "s": f"group:{GROUP}"})

    with pytest.raises(IntegrityError):
        await _insert()
    r = await _call(ns, "PUT", ns.ca, _body())
    assert r.status_code == 200, r.text
    with app_engine.begin() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).one()
        assert tuple(role) == (False, False)
        assert c.execute(text(f"SELECT count(*) FROM {_TABLE}")).scalar() == 0


# ── R8: done-when 1, save, read and remove ──────────────────────────────────

@_DB_GATE
async def test_dw1_an_admin_saves_reads_and_removes_a_policy(ns) -> None:
    scope = {"apps": ["projects"], "projects": [ns.p1]}
    r = await _call(ns, "GET", ns.ca)
    assert (r.status_code, r.json()) == (200, {"policy": None})

    r = await _call(ns, "PUT", ns.ca, _body(scope, subject=f" group:{GROUP.upper()} ",
                                             actions=[]))
    assert r.status_code == 200, r.text
    saved = r.json()["policy"]
    assert (saved["channel_id"], saved["group_subject"], saved["scope"], saved["actions"]) == (
        ns.ca, f"group:{GROUP}", scope, [])
    assert saved["updated_by"] == _email("admin")
    assert _rows(ns, ns.a) == [(ns.a, ns.ca, f"group:{GROUP}", scope, [])]

    # A second save replaces the whole row: one row for each channel.
    r = await _call(ns, "PUT", ns.ca, _body({}))
    assert r.status_code == 200, r.text
    assert _rows(ns, ns.a) == [(ns.a, ns.ca, f"group:{GROUP}", {}, [])]

    r = await _call(ns, "GET", ns.ca)
    assert r.status_code == 200 and r.json()["policy"]["scope"] == {}

    r = await _call(ns, "DELETE", ns.ca)
    assert (r.status_code, r.json()) == (200, {"status": "removed", "channel_id": ns.ca})
    assert _rows(ns, ns.a) == []
    assert (await _call(ns, "GET", ns.ca)).json() == {"policy": None}
    assert (await _call(ns, "DELETE", ns.ca)).status_code == 404, "no row to remove"
    assert [entry[1] for entry in ns.audit] == [
        "org.team_channel_policy_set", "org.team_channel_policy_set",
        "org.team_channel_policy_removed"]
    assert all(entry[0] == _email("admin") for entry in ns.audit)


# ── R8: done-whens 2 to 5 and 17, the 422s ──────────────────────────────────

@_DB_GATE
@pytest.mark.parametrize("subject", ["org", "asha@policy-r8.test", "group:"])
async def test_dw2_a_subject_that_is_not_a_group_is_refused(ns, subject: str) -> None:
    r = await _call(ns, "PUT", ns.ca, _body(subject=subject))
    assert r.status_code == 422, r.text
    assert _rows(ns, ns.a) == []


@_DB_GATE
async def test_dw3_a_group_that_is_not_in_the_org_is_refused(ns) -> None:
    """A7. A slug that only org B holds is not in org A either."""
    only_b = f"onlyb{TAG}"
    _group(ns.p, ns.b, only_b)
    for subject in (f"group:nosuch{TAG}", f"group:{only_b}"):
        r = await _call(ns, "PUT", ns.ca, _body(subject=subject))
        assert r.status_code == 422 and "No group" in r.text, r.text
    assert _rows(ns, ns.a) == []
    # The positive control: the same body with a group of org A passes.
    assert (await _call(ns, "PUT", ns.ca, _body())).status_code == 200


# ── R8: the org predicate of the two group reads (V3, V4) ─────────────────
#
# ``org_group`` has row security since migration 734, and a bypass role reads
# every company. So in ``_GROUP_ORG_SQL`` and in
# ``_GROUP_LOCK_SQL`` the predicate ``organization_id = <bound org>`` is the
# only tenant guard. Org B inserts its twin row FIRST, so a ``.first()``
# without the predicate reads B. A slug that only org B holds makes each
# check deterministic, because it does not depend on the order of the rows.

TWIN = f"twin{TAG}"
ONLY_B = f"lonelyb{TAG}"


@pytest.fixture
def twins(ns):
    """Org B holds ``TWIN`` first, then org A. Org B alone holds ``ONLY_B``.
    The two orgs give the twin different grants and different CRM modes."""
    w = ns
    w.twin_b = _group(w.p, w.b, TWIN)
    w.twin_a = _group(w.p, w.a, TWIN)
    w.only_b = _group(w.p, w.b, ONLY_B)
    w.pt_a = _project(w.p, w.a, f"group:{TWIN}")
    w.pt_b = _project(w.p, w.b, f"group:{TWIN}")
    _crm_access(w.p, w.a, "groups", (f"group:{TWIN}",))
    _crm_access(w.p, w.b, "admins")
    try:
        yield w
    finally:
        for org in (w.a, w.b):
            _admin_sql(w.p, org, "DELETE FROM pm_projects WHERE id = ANY(CAST(:ids AS uuid[]))",
                       ids=[w.pt_a, w.pt_b])
            _admin_sql(w.p, org, "DELETE FROM org_group WHERE organization_id = "
                                 "CAST(:o AS uuid) AND slug = ANY(:s)", s=[TWIN, ONLY_B])


def _nowait(w: Any, gid: str) -> bool:
    """True when a second connection can take FOR UPDATE NOWAIT on the
    ``org_group`` row *gid*. False when another transaction holds a lock."""
    from sqlalchemy.exc import OperationalError

    try:
        with w.p.admin_engine.begin() as c:
            c.execute(text("SELECT id FROM org_group WHERE id = CAST(:g AS uuid) "
                           "FOR UPDATE NOWAIT"), {"g": gid})
    except OperationalError as exc:
        assert "lock" in str(exc).lower(), exc
        return False
    return True


@_DB_GATE
async def test_v3_the_group_read_names_the_bound_org_and_not_a_twin_of_org_b(twins) -> None:
    """V3. The read of ``group:<twin>`` in org A gives the org, the projects
    and the CRM mode of org A. A slug of org B alone gives None."""
    from acb_common.db import tenant_session
    from gateway.team_channels.group_read import bound_group_read

    w = twins
    async with tenant_engine_scope(w.dsn), tenant_session(w.a) as db:
        assert await bound_group_read(db, f"group:{ONLY_B}") is None, (
            "the read found a group of org B")
        read = await bound_group_read(db, f"group:{TWIN}")
        assert read is not None
        vis = read.visibility
        seen = set((await db.execute(text(
            f"SELECT id::text FROM pm_projects WHERE {vis.project_clause('id')}"),
            vis.params)).scalars().all())
    assert vis.organization_id == w.a, "the read took the twin row of org B"
    assert w.pt_a in seen and w.pt_b not in seen
    assert read.crm is True, "the CRM mode of org A admits the twin"


@_DB_GATE
async def test_v4_the_group_lock_takes_the_row_of_the_bound_org_only(twins) -> None:
    """V4. ``lock_group`` in org A locks the twin row of org A. The twin row
    of org B stays free, and a slug of org B alone finds no group."""
    from acb_common.db import tenant_session
    from gateway.team_channels.policy import lock_group

    w = twins
    async with tenant_engine_scope(w.dsn), tenant_session(w.a) as db:
        assert await lock_group(db, ONLY_B, lock="save") is False, (
            "the lock found a group of org B")
        assert _nowait(w, w.only_b), "the lock took the row of org B"
        assert await lock_group(db, TWIN, lock="save") is True
        assert not _nowait(w, w.twin_a), "the lock did not take the row of org A"
        assert _nowait(w, w.twin_b), "the lock took the twin row of org B"


def _api_scope_cases(ns: Any) -> dict[str, Any]:
    return {
        **_BAD_SCOPES,
        "a_project_of_another_org": {"apps": ["projects"], "projects": [ns.p_b]},
        "a_project_that_does_not_exist": {"apps": ["projects"],
                                          "projects": [str(uuid.uuid4())]},
    }


@_DB_GATE
async def test_dw4_each_scope_case_is_refused_and_the_empty_scope_passes(ns) -> None:
    _crm_access(ns.p, ns.a, "everyone")
    for case, scope in sorted(_api_scope_cases(ns).items()):
        r = await _call(ns, "PUT", ns.ca, {"group_subject": f"group:{GROUP}", "scope": scope})
        assert r.status_code == 422, (case, r.text)
        assert _rows(ns, ns.a) == [], case
    r = await _call(ns, "PUT", ns.ca, {"group_subject": f"group:{GROUP}", "org": ns.b})
    assert r.status_code == 422, "an unknown key of the body"
    r = await _call(ns, "PUT", ns.ca, _body({}))
    assert r.status_code == 200, r.text


@_DB_GATE
async def test_dw5_a_save_with_an_action_is_refused(ns) -> None:
    """FO-43c-2a: a save of ``create_task`` with no ``projects`` app is a 422,
    and so is any other name. With ``projects`` in the apps, it saves."""
    r = await _call(ns, "PUT", ns.ca, _body(actions=["create_task"]))
    assert r.status_code == 422 and "action" in r.text, r.text
    r = await _call(ns, "PUT", ns.ca, _body({"apps": ["projects"], "projects": [ns.p1]},
                                             actions=["update_task"]))
    assert r.status_code == 422 and "action" in r.text, r.text
    assert _rows(ns, ns.a) == []
    scope = {"apps": ["projects"], "projects": [ns.p1]}
    r = await _call(ns, "PUT", ns.ca, _body(scope, actions=["create_task"]))
    assert r.status_code == 200, r.text
    assert r.json()["policy"]["actions"] == ["create_task"]
    assert _rows(ns, ns.a) == [(ns.a, ns.ca, f"group:{GROUP}", scope, ["create_task"])]


@_DB_GATE
async def test_dw17_a_save_with_a_custom_field_is_refused(ns) -> None:
    _crm_access(ns.p, ns.a, "everyone")
    r = await _call(ns, "PUT", ns.ca, _body(
        {"apps": ["crm"], "crm_kinds": ["deals"], "fields": {"deals": ["custom"]}}))
    assert r.status_code == 422 and "custom" in r.text, r.text
    r = await _call(ns, "PUT", ns.ca, _body(
        {"apps": ["crm"], "crm_kinds": ["deals"], "fields": {"deals": ["name", "amount"]}}))
    assert r.status_code == 200, r.text


# ── R8: done-whens 6 to 8, limit (a) ────────────────────────────────────────

@_DB_GATE
async def test_dw6_a_project_that_the_group_cannot_read_is_refused(ns) -> None:
    r = await _call(ns, "PUT", ns.ca, _body({"apps": ["projects"], "projects": [ns.p2]}))
    assert r.status_code == 422 and ns.p2 in r.text and "cannot read" in r.text, r.text
    r = await _call(ns, "PUT", ns.ca, _body({"apps": ["projects"],
                                             "projects": [ns.p1, ns.p_org, ns.p2]}))
    assert r.status_code == 422 and ns.p2 in r.text and ns.p1 not in r.text, r.text
    assert _rows(ns, ns.a) == []
    r = await _call(ns, "PUT", ns.ca, _body({"apps": ["projects"],
                                             "projects": [ns.p1, ns.p_org]}))
    assert r.status_code == 200, r.text


@_DB_GATE
async def test_dw7_a_crm_kind_needs_the_crm_access_of_the_group(ns) -> None:
    scope = {"apps": ["crm"], "crm_kinds": ["deals"]}
    for access, groups in ((None, ()), ("admins", (f"group:{GROUP}",)),
                           ("groups", (f"group:other{TAG}",))):
        _crm_access(ns.p, ns.a, access, groups)
        r = await _call(ns, "PUT", ns.ca, _body(scope))
        assert r.status_code == 422 and "CRM" in r.text, (access, r.text)
        r = await _call(ns, "PUT", ns.ca, _body({"apps": ["crm"]}))
        assert r.status_code == 422, ("the app alone needs the CRM too", access)
    assert _rows(ns, ns.a) == []
    _crm_access(ns.p, ns.a, "groups", (f"group:other{TAG}", f"group:{GROUP}"))
    r = await _call(ns, "PUT", ns.ca, _body(scope))
    assert r.status_code == 200, r.text
    _crm_access(ns.p, ns.a, "everyone")
    r = await _call(ns, "PUT", ns.ca, _body(scope))
    assert r.status_code == 200, r.text


@_DB_GATE
async def test_dw8_data_org_read_of_a_member_does_not_widen_the_group(ns) -> None:
    """The member of the group holds ``data:org:read`` and reads P2 and P4.
    The group still reads neither, so each save that names one is a 422."""
    from acb_common.db import tenant_session
    from gateway.team_channels.group_read import bound_group_read

    with ns.p.admin_engine.connect() as c:
        held = c.execute(text(
            "SELECT permission FROM user_permission_override "
            "WHERE user_id = CAST(:u AS uuid)"), {"u": ns.ids["team"]}).scalars().all()
    assert held == ["data:org:read"], "the member holds the wide read"

    async def _read() -> Any:
        async with tenant_engine_scope(ns.dsn), tenant_session(ns.a) as db:
            read = await bound_group_read(db, f"group:{GROUP}")
            vis = read.visibility
            rows = (await db.execute(text(
                f"SELECT id::text FROM pm_projects WHERE {vis.project_clause('id')}"),
                vis.params)).scalars().all()
            return read, set(rows)

    read, seen = await _read()
    assert read.visibility.unrestricted is False and read.visibility.email == ""
    assert read.visibility.groups == (f"group:{GROUP}",) and read.crm is False
    assert {ns.p1, ns.p_org} <= seen and not {ns.p2, ns.p4, ns.p_b} & seen
    for pid in (ns.p2, ns.p4):
        r = await _call(ns, "PUT", ns.ca, _body({"apps": ["projects"], "projects": [pid]}))
        assert r.status_code == 422 and pid in r.text, r.text


# ── R8: done-whens 9 to 11, who reaches a route ─────────────────────────────

@_DB_GATE
async def test_dw9_a_caller_without_access_manage_gets_403_on_each_route(ns) -> None:
    for method, body in (("GET", None), ("PUT", _body()), ("DELETE", None)):
        r = await _call(ns, method, ns.ca, body, who="roster", permissions=_ROSTER)
        assert r.status_code == 403 and "admin:access:manage" in r.text, (method, r.text)
    assert _rows(ns, ns.a) == []


@_DB_GATE
async def test_dw10_an_admin_of_org_b_reaches_no_policy_of_org_a(ns) -> None:
    assert (await _call(ns, "PUT", ns.ca, _body())).status_code == 200
    before = _rows(ns, ns.a)
    for method, body in (("GET", None), ("PUT", _body()), ("DELETE", None)):
        r = await _call(ns, method, ns.ca, body, who="adminb", org=ns.b)
        assert r.status_code == 404, (method, r.text)
    assert _rows(ns, ns.a) == before, "org A keeps its row"
    # Org B's own channel works for org B and is not there for org A.
    r = await _call(ns, "PUT", ns.cb, _body(), who="adminb", org=ns.b)
    assert r.status_code == 200, r.text
    assert _rows(ns, ns.b) == [(ns.b, ns.cb, f"group:{GROUP}", {}, [])]
    assert (await _call(ns, "GET", ns.cb)).status_code == 404
    assert _rows(ns, ns.a) == before


@_DB_GATE
async def test_dw11_an_archived_channel_and_an_org_off_the_flag_get_404(
        ns, monkeypatch) -> None:
    from acb_common import get_settings

    for method, body in (("GET", None), ("PUT", _body()), ("DELETE", None)):
        assert (await _call(ns, method, ns.cx, body)).status_code == 404, method
        assert (await _call(ns, method, "not-a-uuid", body)).status_code == 404, method
    assert _rows(ns, ns.a) == []

    monkeypatch.setattr(get_settings(), "team_channels_orgs", ns.b, raising=False)
    for method, body in (("GET", None), ("PUT", {"bad": "body"}), ("DELETE", None)):
        # A caller with no permission and a bad body: the flag answers first.
        r = await _call(ns, method, ns.ca, body, who="roster", permissions=[])
        assert r.status_code == 404, (method, r.text)
        assert (await _call(ns, method, ns.ca, body)).status_code == 404, method
    assert _rows(ns, ns.a) == []


# ── R8: done-whens 12 to 14, the gate of a group write ──────────────────────

async def _as_admin(w: Any, coro_fn: Any) -> Any:
    from acb_common.db import bind_tenant, release_tenant

    async with tenant_engine_scope(w.dsn):
        token = bind_tenant(w.a)
        try:
            return await coro_fn()
        finally:
            release_tenant(token)


@_DB_GATE
async def test_dw12_a_bound_group_cannot_be_deleted_until_its_channel_is_archived(ns) -> None:
    from fastapi import HTTPException
    from gateway.routes.admin import groups

    _group(ns.p, ns.a, EMPTY)
    admin = _ctx(_email("admin"), ns.a, _FULL)
    try:
        r = await _call(ns, "PUT", ns.ca, _body(subject=f"group:{EMPTY}"))
        assert r.status_code == 200, r.text
        with pytest.raises(HTTPException) as refused:
            await _as_admin(ns, lambda: groups.delete_group(EMPTY, admin=admin))
        assert refused.value.status_code == 409
        assert "Sales floor" in refused.value.detail, refused.value.detail

        _admin_sql(ns.p, ns.a, "UPDATE team_channels SET state = 'archived', "
                               "archived_at = now() WHERE id = CAST(:c AS uuid)", c=ns.ca)
        out = await _as_admin(ns, lambda: groups.delete_group(EMPTY, admin=admin))
        assert out["status"] == "deleted"
    finally:
        _admin_sql(ns.p, ns.a, "DELETE FROM org_group WHERE organization_id = "
                               "CAST(:o AS uuid) AND slug = :s", s=EMPTY)


@_DB_GATE
async def test_dw13_a_member_write_to_a_bound_group_needs_access_manage(ns) -> None:
    from fastapi import HTTPException
    from gateway.routes.admin import groups

    roster = _ctx(_email("roster"), ns.a, _ROSTER)
    full = _ctx(_email("admin"), ns.a, _FULL)
    add = groups.GroupMemberAdd(email=_email("newbie"), grant_center_access=False)

    # The positive control: with no policy, the roster admin adds and removes.
    await _as_admin(ns, lambda: groups.add_group_member(GROUP, add, admin=roster))
    await _as_admin(ns, lambda: groups.remove_group_member(GROUP, _email("newbie"),
                                                           admin=roster))

    assert (await _call(ns, "PUT", ns.ca, _body())).status_code == 200
    with pytest.raises(HTTPException) as refused:
        await _as_admin(ns, lambda: groups.add_group_member(GROUP, add, admin=roster))
    assert refused.value.status_code == 403 and "Sales floor" in refused.value.detail
    with pytest.raises(HTTPException) as refused:
        await _as_admin(ns, lambda: groups.remove_group_member(GROUP, _email("team"),
                                                               admin=roster))
    assert refused.value.status_code == 403
    with ns.p.admin_engine.connect() as c:
        assert c.execute(text(
            "SELECT count(*) FROM org_group_member WHERE group_id = CAST(:g AS uuid)"),
            {"g": ns.ids["gid"]}).scalar() == 1, "only the seeded member"

    await _as_admin(ns, lambda: groups.add_group_member(GROUP, add, admin=full))
    await _as_admin(ns, lambda: groups.remove_group_member(GROUP, _email("newbie"), admin=full))


async def _still_waiting(task: asyncio.Task, seconds: float = 1.5) -> bool:
    """True when *task* has not finished after *seconds*: it waits on a lock."""
    await asyncio.sleep(seconds)
    return not task.done()


@_DB_GATE
async def test_dw14_a_save_that_holds_the_group_lock_makes_a_delete_wait(
        ns, monkeypatch) -> None:
    """The save stops after its group lock, inside the read of the group. A
    delete of that group then waits on the lock. After the save commits, the
    delete reads the new policy and gets 409."""
    from acb_common.db import bind_tenant, release_tenant
    from fastapi import HTTPException
    from gateway.routes.admin import groups
    from gateway.team_channels import policy

    _group(ns.p, ns.a, EMPTY)
    admin = _ctx(_email("admin"), ns.a, _FULL)
    locked, release = asyncio.Event(), asyncio.Event()
    real_read = policy.bound_group_read

    async def _paused(*a: Any, **k: Any) -> Any:
        locked.set()
        await release.wait()
        return await real_read(*a, **k)

    monkeypatch.setattr(policy, "bound_group_read", _paused)
    try:
        async with tenant_engine_scope(ns.dsn):
            token = bind_tenant(ns.a)
            try:
                put = asyncio.create_task(_http(
                    admin, ns.a, "PUT", f"/admin/team-channels/{ns.ca}/policy",
                    _body(subject=f"group:{EMPTY}")))
                await asyncio.wait_for(locked.wait(), 30)
                gone = asyncio.create_task(groups.delete_group(EMPTY, admin=admin))
                assert await _still_waiting(gone), "the delete ran inside the save"
                release.set()
                r = await asyncio.wait_for(put, 60)
                with pytest.raises(HTTPException) as refused:
                    await asyncio.wait_for(gone, 60)
            finally:
                release.set()
                release_tenant(token)
        assert r.status_code == 200, r.text
        assert refused.value.status_code == 409 and "Sales floor" in refused.value.detail
        assert _rows(ns, ns.a) == [(ns.a, ns.ca, f"group:{EMPTY}", {}, [])]
    finally:
        _admin_sql(ns.p, ns.a, f"DELETE FROM {_TABLE} WHERE organization_id = "
                               "CAST(:o AS uuid)")
        _admin_sql(ns.p, ns.a, "DELETE FROM org_group WHERE organization_id = "
                               "CAST(:o AS uuid) AND slug = :s", s=EMPTY)


@_DB_GATE
async def test_dw14_a_save_that_holds_the_group_lock_makes_a_member_write_wait(
        ns, monkeypatch) -> None:
    """A11. A member write takes FOR SHARE, and two FOR SHARE locks do not
    wait for each other. The save takes FOR NO KEY UPDATE, so the member
    write waits, and after the commit it reads the policy and gets 403."""
    from acb_common.db import bind_tenant, release_tenant
    from fastapi import HTTPException
    from gateway.routes.admin import groups
    from gateway.team_channels import policy

    admin = _ctx(_email("admin"), ns.a, _FULL)
    roster = _ctx(_email("roster"), ns.a, _ROSTER)
    add = groups.GroupMemberAdd(email=_email("newbie"), grant_center_access=False)
    locked, release = asyncio.Event(), asyncio.Event()
    real_read = policy.bound_group_read

    async def _paused(*a: Any, **k: Any) -> Any:
        locked.set()
        await release.wait()
        return await real_read(*a, **k)

    monkeypatch.setattr(policy, "bound_group_read", _paused)
    try:
        async with tenant_engine_scope(ns.dsn):
            token = bind_tenant(ns.a)
            try:
                put = asyncio.create_task(_http(
                    admin, ns.a, "PUT", f"/admin/team-channels/{ns.ca}/policy", _body()))
                await asyncio.wait_for(locked.wait(), 30)
                write = asyncio.create_task(groups.add_group_member(GROUP, add, admin=roster))
                assert await _still_waiting(write), "the member write ran inside the save"
                release.set()
                r = await asyncio.wait_for(put, 60)
                with pytest.raises(HTTPException) as refused:
                    await asyncio.wait_for(write, 60)
            finally:
                release.set()
                release_tenant(token)
        assert r.status_code == 200, r.text
        assert refused.value.status_code == 403 and "Sales floor" in refused.value.detail
        with ns.p.admin_engine.connect() as c:
            assert c.execute(text(
                "SELECT count(*) FROM org_group_member WHERE group_id = CAST(:g AS uuid)"),
                {"g": ns.ids["gid"]}).scalar() == 1, "the newbie did not join"
    finally:
        _admin_sql(ns.p, ns.a, "DELETE FROM org_group_member WHERE group_id = "
                               "CAST(:g AS uuid) AND user_id <> CAST(:u AS uuid)",
                   g=ns.ids["gid"], u=ns.ids["team"])


@_DB_GATE
async def test_dw15_the_integration_case_still_comes_first(ns) -> None:
    """A rule of who can use an integration that names the group still gives
    its own 409, before the channel case reads anything."""
    from fastapi import HTTPException
    from gateway.routes.admin import groups

    _group(ns.p, ns.a, EMPTY)
    admin = _ctx(_email("admin"), ns.a, _FULL)
    _admin_sql(ns.p, ns.a, "UPDATE organization SET settings = CAST(:v AS jsonb) "
                           "WHERE id = CAST(:o AS uuid)",
               v=json.dumps({"integration_access": {"mcp-x": {"subjects": [f"group:{EMPTY}"]}}}))
    try:
        assert (await _call(ns, "PUT", ns.ca, _body(subject=f"group:{EMPTY}"))).status_code == 200
        with pytest.raises(HTTPException) as refused:
            await _as_admin(ns, lambda: groups.delete_group(EMPTY, admin=admin))
        assert refused.value.status_code == 409
        assert "integration" in refused.value.detail, refused.value.detail
    finally:
        _admin_sql(ns.p, ns.a, "UPDATE organization SET settings = '{}'::jsonb "
                               "WHERE id = CAST(:o AS uuid)")
        _admin_sql(ns.p, ns.a, f"DELETE FROM {_TABLE} WHERE organization_id = "
                               "CAST(:o AS uuid)")
        _admin_sql(ns.p, ns.a, "DELETE FROM org_group WHERE organization_id = "
                               "CAST(:o AS uuid) AND slug = :s", s=EMPTY)
