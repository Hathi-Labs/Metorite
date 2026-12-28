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
