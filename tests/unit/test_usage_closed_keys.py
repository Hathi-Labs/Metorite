"""USG-2 (task 7035): the record of module use holds keys of a closed list only.

Spec: ``project-docs/specs/operator_usage_analytics.md`` §3 and §4. USG-3 adds
the door of the Console and the compare of the two copies to this file.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from acb_common import usage_keys
from gateway import usage_presence, usage_totals
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]
MANIFESTS = ROOT / "packages" / "acb_common" / "acb_common" / "app_manifests" / "shell"
MIGRATION = next((ROOT / "infra" / "postgres").glob("[0-9]*_usage_presence.sql"))


def test_the_modules_are_the_shell_manifests_and_the_custom_app() -> None:
    ids = {json.loads(p.read_text(encoding="utf-8"))["id"] for p in MANIFESTS.glob("*.json")}
    assert len(ids) > 20
    assert ids | {"custom-app"} == usage_keys.MODULE_KEYS
    assert "custom-app" not in ids


def test_each_act_has_one_source() -> None:
    assert set(usage_totals.ACT_SOURCES) == usage_keys.ACT_KEYS


def test_the_migration_and_the_lists_agree() -> None:
    sql = MIGRATION.read_text(encoding="utf-8")
    roles = re.search(r"role IN \(([^)]*)\)", sql).group(1)
    assert set(re.findall(r"'([a-z]+)'", roles)) == usage_keys.ROLE_LABELS
    apps = re.search(r"OR key IN \(([^)]*)\)", sql).group(1)
    assert set(re.findall(r"'([a-z_-]+)'", apps)) == usage_keys.APP_ID_KEYS
    shapes = re.findall(r"~ '(\^[^']+\$)'", sql)
    assert len(shapes) == 2
    assert all(re.fullmatch(shapes[0], k) for k in usage_keys.MODULE_KEYS)
    assert all(re.fullmatch(shapes[1], k) for k in usage_keys.MODULE_KEYS | usage_keys.ACT_KEYS)


def test_the_migration_has_one_number() -> None:
    number = MIGRATION.name.split("_")[0]
    twins = [p.name for p in MIGRATION.parent.glob(f"{number}_*.sql")]
    assert twins == [MIGRATION.name]


def test_the_body_has_two_fields() -> None:
    assert set(usage_presence.PresenceBody.model_fields) == {"module", "app_id"}


@pytest.mark.parametrize("module", sorted(usage_keys.MODULE_KEYS))
def test_each_key_of_the_list_is_taken(module: str) -> None:
    assert usage_presence.PresenceBody(module=module).module == module


@pytest.mark.parametrize("module", [
    "", "CRM", "crm ", "crm/deals", "app:acme-payroll", "unknown", "app_made", "/crm?q=acme",
])
def test_a_word_outside_the_list_is_refused(module: str) -> None:
    with pytest.raises(ValidationError):
        usage_presence.PresenceBody(module=module)


@pytest.mark.parametrize("field", [
    "url", "path", "title", "text", "search", "name", "slug", "department", "job_title", "at",
])
def test_a_field_outside_the_list_is_refused(field: str) -> None:
    with pytest.raises(ValidationError):
        usage_presence.PresenceBody(**{"module": "crm", field: "x"})


#: The first part of each route that writes a row of an act source (§4.2).
_ACT_ROUTES = ("/apps", "/studio", "/workflows", "/admin", "/integrations", "/connections",
               "/signin", "/auth")
#: The Studio writes of an outside agent that make no row of an act.
_NOT_AN_ACT = {
    ("PUT", "/studio/packages/{package_id}/tree"),
    ("POST", "/studio/packages/{package_id}/tree/check"),
    ("POST", "/studio/folder/check"),
    ("POST", "/studio/packages/{package_id}/backups"),
    ("POST", "/studio/packages/{package_id}/backups/{backup_id}/import"),
    ("POST", "/studio/packages/{package_id}/backups/{backup_id}/restore"),
    # A read with a body.
    ("POST", "/connections/api/{name}/read"),
}


def test_an_outside_agent_reaches_two_act_routes_only() -> None:
    """Both write ``via``. A new route of an agent must come here first, with
    its ``via`` and the filter of its source, or with the reason it is no act."""
    from acb_auth import agent_oauth
    from acb_common import app_manifests

    reach = (set(agent_oauth.MCP_ROUTES) | set(app_manifests.door_routes())
             | set(app_manifests.SANDBOX_ROUTES) | set(app_manifests.SANDBOX_WRITE_ROUTES))
    assert len(reach) > 50
    acts = {pair for pair in reach if pair[0] != "GET"
            and pair[1].startswith(tuple(f"{p}/" for p in _ACT_ROUTES) + _ACT_ROUTES)}
    assert acts - _NOT_AN_ACT == {
        ("POST", "/studio/packages/tree"),                    # app_made
        ("POST", "/studio/packages/{package_id}/versions"),  # app_published
    }
    for key in ("app_made", "app_published", "app_shared"):
        assert "'via'" in usage_totals.ACT_SOURCES[key]


def test_a_dispatched_run_reaches_no_act_route() -> None:
    """USG-3: the act of an agent that a person gave a task in Projects does not
    count for the person. The run gate gives such a run a 404 on each route that
    is not on its list, and the list holds no route of an act source. A new act
    route of a run must first write ``via``."""
    from gateway.routes.projects.run_gate import RUN_ALLOWED_ROUTES

    assert len(RUN_ALLOWED_ROUTES) > 10
    assert [p for _m, p in RUN_ALLOWED_ROUTES if p.startswith(_ACT_ROUTES)] == []
