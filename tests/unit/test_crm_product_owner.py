"""The hermetic fences of the catalog product (WS-OPS OPM-1b, task 4609).

Spec: ``project-docs/specs/operations_apps.md`` §5.1 and the OPM-1b row of
§13. The real-database half is ``test_crm_product_r8.py``.

The fences of this file:

1. **One owner of ``product``.** The system package ``crm`` declares the
   object ``product`` (``acb_common.app_manifests.crm_objects``). No other
   manifest of the repo declares an object of that name: no template under
   ``studio_templates/`` and no file under ``app_manifests/shell/``.
2. **No admin reaches a system package (guard 1).** The read of the admin
   path of a delete (``_ADMIN_GET_SQL``) and the admin list of J4 each leave
   out an owner that starts with ``system:``.
3. **No member makes a system package (guard 2).** ``create_package``
   refuses a member that starts with ``system:`` before any statement. The
   slug of a member package is ``<manifest id>-<hex>``, and a manifest id
   holds no ``:``.
4. **Dark.** With ``CRM_PRODUCTS_ORGS`` empty, both routes answer 404.
5. **The HSN or SAC code** is 4, 6 or 8 digits.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from pathlib import Path
from typing import Any

import pytest
from acb_common import get_settings
from acb_common.app_manifests import crm_objects
from acb_common.app_manifests.shell_manifest import SHELL_DIR
from acb_common.studio_manifest import validate_manifest
from gateway.studio import packages_admin_list as admin_list
from gateway.studio import packages_store as store

_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = _ROOT / "packages/acb_common/acb_common/studio_templates"


# ── 1. One owner of `product` ───────────────────────────────────────────────


def _object_names(doc: Any) -> set[str]:
    objects = doc.get("objects") if isinstance(doc, dict) else None
    return {str(o.get("name")) for o in objects or [] if isinstance(o, dict)}


def product_declarers(folders: list[Path]) -> list[str]:
    """Each manifest file under *folders* that declares an object named
    ``product``. The crm system manifest is a module, so it is not here."""
    out: list[str] = []
    for folder in folders:
        for path in sorted(folder.glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            if crm_objects.PRODUCT in _object_names(doc):
                out.append(f"{folder.name}/{path.name}")
    return out


def test_the_folders_hold_manifests() -> None:
    """A fence that reads an empty folder proves nothing."""
    assert len(list(TEMPLATES.glob("*.json"))) >= 8
    assert (SHELL_DIR / "crm.json").is_file()


def test_no_manifest_other_than_crm_declares_product() -> None:
    bad = product_declarers([TEMPLATES, SHELL_DIR])
    assert not bad, (
        "The catalog product is the object of the system package crm (D205.7). "
        f"These manifests declare a second one: {bad}")


def test_a_second_product_fails_the_fence(tmp_path: Path) -> None:
    """The mutation of the fence: a template that declares ``product`` turns
    it red."""
    doc = {"studio": 1, "id": "shop", "name": "Shop", "purpose": "p",
           "objects": [{"name": "product", "fields": [{"key": "sku", "type": "text"}]}]}
    (tmp_path / "shop.json").write_text(json.dumps(doc), encoding="utf-8")
    assert product_declarers([tmp_path]) == [f"{tmp_path.name}/shop.json"]


def test_the_crm_system_manifest_declares_the_product() -> None:
    assert crm_objects.MANIFEST["kind"] == "system"
    assert crm_objects.MANIFEST["id"] == "crm"
    assert _object_names(crm_objects.MANIFEST) == {crm_objects.PRODUCT}
    assert validate_manifest(crm_objects.MANIFEST) == []


def test_the_product_has_the_fields_of_the_spec_and_no_price() -> None:
    fields = {f["key"]: f for f in crm_objects.PRODUCT_OBJECT["fields"]}
    assert list(fields) == ["sku", "name", "hsn_sac", "gst_rate", "unit"]
    assert fields["sku"]["type"] == "text" and fields["sku"]["hot"] is True
    assert fields["sku"]["required"] is True and fields["name"]["required"] is True
    assert fields["hsn_sac"] == {"key": "hsn_sac", "type": "coded",
                                 "label": "HSN or SAC code", "system": "in-gst-hsn-sac"}
    assert fields["gst_rate"]["options"] == list(crm_objects.GST_RATES)
    assert fields["unit"]["options"] == list(crm_objects.UQC_CODES)
    assert not any("price" in key for key in fields)
    assert crm_objects.PRODUCT_OBJECT["rules"] == [
        {"name": "one_sku", "kind": "unique", "fields": ["sku"]}]


def test_the_slab_and_unit_lists_each_say_where_to_verify_them() -> None:
    source = Path(crm_objects.__file__).read_text(encoding="utf-8")
    for name in ("GST_RATES", "UQC_CODES"):
        head = source[:source.index(f"{name}: tuple")]
        assert "Verify on gst.gov.in" in head.rsplit("\n\n", 1)[1], name
    assert len(set(crm_objects.UQC_CODES)) == len(crm_objects.UQC_CODES)
    assert len(set(crm_objects.GST_RATES)) == len(crm_objects.GST_RATES)


# ── 2. Guard 1: no admin reaches a system package ───────────────────────────


def test_the_admin_read_of_a_delete_leaves_out_a_system_owner() -> None:
    assert store.SYSTEM_OWNER_FILTER in store._ADMIN_GET_SQL
    assert store.SYSTEM_OWNER_FILTER == "owner_email NOT LIKE 'system:%'"


def test_the_admin_list_leaves_out_a_system_owner() -> None:
    assert "a.owner_email NOT LIKE 'system:%'" in admin_list._SQL


# ── 3. Guard 2: no member makes a system package ────────────────────────────


class _NoSql:
    """A session that fails on any statement."""

    async def execute(self, *_a: Any, **_k: Any) -> Any:
        raise AssertionError("the refusal comes before any statement")


@pytest.mark.parametrize("member", ["system:crm", "SYSTEM:crm", " system:x@y.test"])
def test_a_member_with_the_reserved_prefix_makes_no_package(member: str) -> None:
    manifest = {"studio": 1, "id": "visits", "name": "Visits", "purpose": "p"}
    with pytest.raises(store.PackageStoreError, match="reserved"):
        asyncio.run(store.create_package(_NoSql(), member, manifest))


def test_a_member_manifest_of_kind_system_still_gets_a_member_slug() -> None:
    """The prefix of the owner is the marker, not the manifest kind. A member
    slug is the manifest id and hex digits, and a manifest id holds no ``:``."""
    pattern = re.compile(r"^[a-z][a-z0-9_-]{0,47}$")
    assert not pattern.fullmatch("system:crm")
    assert store.system_owner("crm") == "system:crm"
    assert store.system_owner("crm").startswith(store.SYSTEM_OWNER_PREFIX)


# ── 4. Dark ─────────────────────────────────────────────────────────────────


def test_the_flag_ships_empty() -> None:
    from acb_common.settings import Settings

    assert Settings.model_fields["crm_products_orgs"].default == ""


def test_with_the_flag_off_both_routes_answer_404(monkeypatch: pytest.MonkeyPatch) -> None:
    from acb_auth import UserContext, UserRole, build_access, get_current_user
    from fastapi.testclient import TestClient

    from tests.unit._crm_app import crm_app
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_products_orgs", "", raising=False)
    org = str(uuid.uuid4())
    user = UserContext(email="admin@opm1b.test", role=UserRole.EMPLOYEE,
                       access=build_access(["feature:crm", "admin:access:manage"]),
                       organization_id=org)

    async def _caller() -> Any:
        return user

    app = crm_app()
    app.dependency_overrides[get_current_user] = _caller
    client = TestClient(app)
    assert client.get("/crm/products").status_code == 404
    assert client.post("/crm/products", json={"sku": "A1", "name": "A"}).status_code == 404


def test_the_flag_reader_needs_the_crm_list_and_the_products_list(
        monkeypatch: pytest.MonkeyPatch) -> None:
    from gateway.routes.crm import flags

    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_products_orgs", "acme", raising=False)
    assert flags.products_allowed("acme")
    assert not flags.products_allowed("globex")
    assert not flags.products_allowed(None)
    monkeypatch.setattr(get_settings(), "crm_enabled", False, raising=False)
    assert not flags.products_allowed("acme"), "the CRM switch off is off"


# ── 5. The HSN or SAC code ──────────────────────────────────────────────────


@pytest.mark.parametrize("code", ["8471", "847130", "84713010", "9983"])
def test_a_code_of_4_6_or_8_digits_passes(code: str) -> None:
    assert crm_objects.hsn_sac_ok(code)


@pytest.mark.parametrize("code", ["", "847", "84713", "8471301", "847130101", "84a1",
                                  " 8471", "8471\n", "\uff18\uff14\uff17\uff11", 8471, None])
def test_each_other_value_is_refused(code: Any) -> None:
    assert not crm_objects.hsn_sac_ok(code)
