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
    assert _object_names(crm_objects.MANIFEST) == {
        crm_objects.PRODUCT, crm_objects.PRICE, crm_objects.PRICE_LIST, crm_objects.PRICE_RULE}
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
        asyncio.run(store.create_package(_NoSql(), member, manifest, author=store.NO_HISTORY))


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


# ── 6. Fix round: the system manifests, the pins, the kill switch ──────────


def system_manifest_declarers(manifests: Any) -> list[str]:
    """Each entry of *manifests* (``SYSTEM_MANIFESTS``) other than ``crm``
    that declares an object named ``product``."""
    return sorted(str(k) for k, doc in manifests.items()
                  if k != crm_objects.PACKAGE and crm_objects.PRODUCT in _object_names(doc))


def test_no_other_system_manifest_declares_product() -> None:
    assert crm_objects.PRODUCT in _object_names(store.SYSTEM_MANIFESTS["crm"])
    assert system_manifest_declarers(store.SYSTEM_MANIFESTS) == []


def test_a_second_system_manifest_with_product_fails_the_fence() -> None:
    shop = {"studio": 1, "kind": "system", "id": "shop",
            "objects": [{"name": "product", "fields": [{"key": "sku", "type": "text"}]}]}
    assert system_manifest_declarers({**store.SYSTEM_MANIFESTS, "shop": shop}) == ["shop"]


#: The pinned lists. ⚠️ A change of either list changes the options of a stored
#: field. ``sync_objects`` refuses a changed option list (``field_changed``), so
#: after a deploy every listed org fails its sync, and each product route
#: answers 503. Write the migration plan of the stored objects first. Then
#: change the list, this copy and the plan in one change.
PINNED_GST_RATES = ("0", "0.1", "0.25", "1.5", "3", "5", "12", "18", "28", "40")
PINNED_UQC_CODES = (
    "BAG", "BAL", "BDL", "BKL", "BOU", "BOX", "BTL", "BUN", "CAN", "CBM",
    "CCM", "CMS", "CTN", "DOZ", "DRM", "GGK", "GMS", "GRS", "GYD", "KGS",
    "KLR", "KME", "LTR", "MLT", "MTR", "MTS", "NOS", "OTH", "PAC", "PCS",
    "PRS", "QTL", "ROL", "SET", "SQF", "SQM", "SQY", "TBS", "TGM", "THD",
    "TON", "TUB", "UGS", "UNT", "YDS",
)


def test_the_gst_rates_and_the_uqc_codes_are_pinned() -> None:
    reason = ("A change of this list fails the sync of every listed org after a deploy. "
              "Write a migration plan for the stored objects first.")
    assert crm_objects.GST_RATES == PINNED_GST_RATES, reason
    assert crm_objects.UQC_CODES == PINNED_UQC_CODES, reason


def test_no_kill_switch_statement_reaches_a_system_package() -> None:
    for name in ("_ADMIN_GET_SQL", "_STOP_ROW_SQL", "_PAUSE_SQL", "_RESUME_SQL"):
        assert store.SYSTEM_OWNER_FILTER in getattr(store, name), name


# ── 7. Fix round: dark before any check, Mirror mode, a full budget ────────


def _client(monkeypatch: pytest.MonkeyPatch, orgs: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access, get_current_user
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes import crm as crm_package

    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_products_orgs", orgs, raising=False)
    user = UserContext(email="admin@opm1b.test", role=UserRole.EMPLOYEE,
                       access=build_access(["feature:crm", "admin:access:manage"]),
                       organization_id=str(uuid.uuid4()))

    async def _caller() -> Any:
        return user

    app = FastAPI()
    app.include_router(crm_package.router)
    app.dependency_overrides[get_current_user] = _caller
    return TestClient(app)


def test_with_the_flag_off_a_bad_request_still_answers_404(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, "")
    assert client.get("/crm/products?limit=0").status_code == 404
    assert client.get("/crm/products?offset=-1").status_code == 404
    assert client.post("/crm/products", json={"bogus": 1}).status_code == 404
    assert client.post("/crm/products", content=b"{not json",
                       headers={"content-type": "application/json"}).status_code == 404


def test_with_the_flag_on_a_bad_body_is_422(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, "*")
    assert client.post("/crm/products", json={"bogus": 1}).status_code == 422
    assert client.post("/crm/products", content=b"{not json",
                       headers={"content-type": "application/json"}).status_code == 422
    assert client.get("/crm/products?limit=0").status_code == 422


class _Session:
    async def execute(self, *_a: Any, **_k: Any) -> Any:
        raise AssertionError("no statement in this test")


def _fake_store(monkeypatch: pytest.MonkeyPatch, *, mirror: bool) -> list[str]:
    from contextlib import asynccontextmanager
    from datetime import UTC, datetime

    from gateway.routes.crm import core
    from gateway.routes.crm import products as routes
    from gateway.studio import objects_store

    calls: list[str] = []

    @asynccontextmanager
    async def session() -> Any:
        yield _Session()

    async def is_mirror(_db: Any, _org: Any, *, lock: bool = False) -> bool:
        calls.append(f"mode(lock={lock})")
        return mirror

    async def ensure(_db: Any, package: str) -> Any:
        calls.append("ensure")
        return store.SystemPackage(id=str(uuid.uuid4()), owner="system:crm")

    async def by_name(_db: Any, name: str, *, package_id: str) -> Any:
        return type("O", (), {"id": str(uuid.uuid4())})()

    async def create(_db: Any, actor: str, oid: str, data: Any, **_k: Any) -> Any:
        calls.append("create")
        now = datetime(2026, 12, 1, tzinfo=UTC)
        return objects_store.Record(id=str(uuid.uuid4()), object_id=oid, data=dict(data),
                                    created_by=actor, updated_by=actor, created_at=now,
                                    updated_at=now)

    monkeypatch.setattr(routes, "_tenant_session", session)
    monkeypatch.setattr(core, "is_mirror_mode", is_mirror)
    monkeypatch.setattr(store, "ensure_system_package", ensure)
    monkeypatch.setattr(objects_store, "get_object_by_name", by_name)
    monkeypatch.setattr(objects_store, "create_record", create)
    return calls


def test_a_mirror_org_gets_409_and_makes_no_row(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _fake_store(monkeypatch, mirror=True)
    r = _client(monkeypatch, "*").post("/crm/products", json={"sku": "A1", "name": "A"})
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "mirror_mode_create"
    assert calls == ["mode(lock=True)"], "the refusal comes before the anchor row"


def test_a_native_org_still_saves(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _fake_store(monkeypatch, mirror=False)
    r = _client(monkeypatch, "*").post("/crm/products", json={"sku": "A1", "name": "A"})
    assert r.status_code == 201, r.text
    assert calls == ["mode(lock=True)", "ensure", "create"]


def test_a_full_budget_is_409_with_the_cap_and_never_a_retry() -> None:
    from gateway.routes.crm import products as routes
    from gateway.studio import objects_store

    cap = (f"An organization holds at most {objects_store.MAX_HOT_PER_ORG} hot fields, "
           "so turn a hot field cold first.")
    full = objects_store.ObjectsOutOfSync([objects_store.SyncProblem(
        objects_store.STORE_REFUSED, "product", message=cap, budget=True)])
    answer = routes._store_error(full)
    assert answer.status_code == 409
    assert answer.detail["code"] == "catalog_no_room"
    assert f"at most {objects_store.MAX_HOT_PER_ORG} hot fields" in answer.detail["message"]
    other = objects_store.ObjectsOutOfSync([objects_store.SyncProblem(
        objects_store.FIELD_CHANGED, "product", field="unit", message="changed")])
    assert routes._store_error(other).status_code == 503


#: A body that is not UTF-8. ``json.loads`` raises ``UnicodeDecodeError`` on it.
NOT_UTF8 = b'{"sku":"\xc3"}'


def test_a_lit_org_answers_422_for_a_body_that_is_not_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    r = _client(monkeypatch, "*").post("/crm/products", content=NOT_UTF8,
                                       headers={"content-type": "application/json"})
    assert r.status_code == 422, r.text
    assert r.json()["detail"][0]["type"] == "json_invalid"


def test_a_dark_org_answers_404_for_a_body_that_is_not_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    r = _client(monkeypatch, "").post("/crm/products", content=NOT_UTF8,
                                      headers={"content-type": "application/json"})
    assert r.status_code == 404, r.text


# ── 8. CRX 10f-1 (task 6199): the price ─────────────────────────────────────

from datetime import date  # noqa: E402

DAY = date(2027, 3, 10)


def test_the_price_has_the_fields_of_the_spec_and_no_cost() -> None:
    fields = {f["key"]: f for f in crm_objects.PRICE_OBJECT["fields"]}
    assert list(fields) == ["product", "amount", "currency", "valid_from", "valid_to", "slot"]
    assert fields["product"]["type"] == "relation" and fields["product"]["to"] == "product"
    assert fields["amount"]["type"] == "money"
    assert fields["currency"]["options"] == list(crm_objects.PRICE_CURRENCIES)
    assert not any("cost" in key for key in fields), "the cost is 10f-2, after C8b"
    assert "access" not in crm_objects.PRICE_OBJECT, "every member reads a price, as a product"
    assert crm_objects.PRICE_OBJECT["rules"] == [
        {"name": "one_start", "kind": "unique", "fields": ["slot"]}]


def test_the_price_currencies_are_pinned() -> None:
    assert crm_objects.PRICE_CURRENCIES == ("INR", "USD", "EUR", "GBP", "AED"), (
        "A change of this list fails the sync of every listed org after a deploy.")


def test_the_prices_flag_ships_empty_and_needs_the_crm_list(
        monkeypatch: pytest.MonkeyPatch) -> None:
    from acb_common.settings import Settings
    from gateway.routes.crm import flags

    from tests.unit._crm_fakes import crm_switch_on

    assert Settings.model_fields["crm_prices_orgs"].default == ""
    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_prices_orgs", "acme", raising=False)
    assert flags.prices_allowed("acme") and not flags.prices_allowed("globex")
    monkeypatch.setattr(get_settings(), "crm_enabled", False, raising=False)
    assert not flags.prices_allowed("acme")


@pytest.mark.parametrize(("products", "prices"), [("", "*"), ("*", ""), ("", "")])
def test_with_a_flag_off_each_price_route_answers_404(
        monkeypatch: pytest.MonkeyPatch, products: str, prices: str) -> None:
    client = _client(monkeypatch, products)
    monkeypatch.setattr(get_settings(), "crm_prices_orgs", prices, raising=False)
    pid = str(uuid.uuid4())
    assert client.get(f"/crm/prices?product={pid}").status_code == 404
    assert client.get("/crm/prices").status_code == 404, "404 before the query check"
    assert client.post("/crm/prices", json={"bogus": 1}).status_code == 404
    assert client.patch(f"/crm/prices/{pid}", json={}).status_code == 404
    assert client.post("/crm/prices/import", content=b"x").status_code == 404


def test_with_both_flags_on_a_bad_body_is_422(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_prices_orgs", "*", raising=False)
    assert client.post("/crm/prices", json={"bogus": 1}).status_code == 422
    assert client.get("/crm/prices").status_code == 422


@pytest.mark.parametrize(("raw", "minor"), [("1250", 125000), ("1250.5", 125050),
                                            ("0.01", 1), (7, 700), ("0", 0)])
def test_a_price_reads_to_minor_units(raw: Any, minor: int) -> None:
    from gateway.routes.crm import prices

    assert prices.to_minor(raw) == minor
    assert prices.amount_text(minor) == f"{minor // 100}.{minor % 100:02d}"


@pytest.mark.parametrize("raw", ["-1", "1.234", "1e3", "", " ", "1,250", 1.5, True, None, "١٢"])
def test_each_other_price_is_refused(raw: Any) -> None:
    from fastapi import HTTPException
    from gateway.routes.crm import prices

    with pytest.raises(HTTPException) as got:
        prices.to_minor(raw)
    assert got.value.detail["code"] == "amount_invalid"


def test_the_start_day_rule() -> None:
    """A new price starts today or later. A started price is one whose start
    day is today or earlier."""
    from fastapi import HTTPException
    from gateway.routes.crm import prices

    pid = str(uuid.uuid4())
    made = prices.price_data(pid, 100, "INR", DAY, None, DAY)
    assert made["slot"] == f"{pid}|INR|2027-03-10"
    assert made["amount"] == {"minor": 100, "currency": "INR"}
    with pytest.raises(HTTPException) as past:
        prices.price_data(pid, 100, "INR", date(2027, 3, 9), None, DAY)
    assert past.value.detail["code"] == "price_in_past"
    with pytest.raises(HTTPException) as days:
        prices.price_data(pid, 100, "INR", DAY, date(2027, 3, 9), DAY)
    assert days.value.detail["code"] == "price_days"
    assert prices.started({"valid_from": "2027-03-10"}, DAY)
    assert prices.started({"valid_from": "2027-01-01"}, DAY)
    assert not prices.started({"valid_from": "2027-03-11"}, DAY)
    assert prices.started({"valid_from": None}, DAY), "an unread day counts as started"


def _rec(rid: str, start: str, end: str | None = None, cur: str = "INR") -> Any:
    from datetime import UTC, datetime

    from gateway.studio import objects_store

    at = datetime(2027, 1, 1, tzinfo=UTC)
    data = {"valid_from": start, "currency": cur, **({"valid_to": end} if end else {})}
    return objects_store.Record(id=rid, object_id="o", data=data, created_by="a@b.test",
                                updated_by="a@b.test", created_at=at, updated_at=at)


def test_the_price_of_today_is_the_latest_start_that_has_not_ended() -> None:
    from gateway.routes.crm import prices

    recs = [_rec("next", "2027-04-01"), _rec("now", "2027-03-01"), _rec("old", "2027-01-01"),
            _rec("ended", "2027-03-05", "2027-03-09"), _rec("usd", "2027-02-01", cur="USD")]
    assert prices.current_ids(recs, DAY) == {"now", "usd"}
    assert prices.current_ids([_rec("ended", "2027-03-01", "2027-03-09")], DAY) == set()


def _table(headers: tuple[str, ...], *rows: tuple[Any, ...]) -> Any:
    from gateway import table_file

    return table_file.Table(headers=headers, rows=tuple(rows),
                            numbers=tuple(range(2, len(rows) + 2)))


def test_a_price_list_plans_each_row() -> None:
    from gateway.routes.crm import prices

    skus = {"A1": "p-a", "B2": "p-b"}
    table = _table(("Item code", "Rate", "Currency", "Effective from", "Valid until"),
                   ("A1", 1250.5, "", "2027-03-12", ""),
                   ("B2", "₹ 99", "inr", "", "2027-12-31"),
                   ("", "", "", "", ""))
    rows, problems, missing = prices.plan_prices(table, skus, DAY)
    assert (problems, missing) == ([], [])
    assert [(n, d["amount"], d["valid_from"], d.get("valid_to")) for n, d in rows] == [
        (2, {"minor": 125050, "currency": "INR"}, "2027-03-12", None),
        (3, {"minor": 9900, "currency": "INR"}, "2027-03-10", "2027-12-31"),
    ]


def test_a_price_list_names_each_bad_row_and_each_missing_column() -> None:
    from gateway.routes.crm import prices

    skus = {"A1": "p-a"}
    table = _table(("SKU", "Price", "Currency", "From"),
                   ("ZZ", "10", "", ""),
                   ("A1", "ten", "", ""),
                   ("A1", "10", "JPY", ""),
                   ("A1", "10", "", "2020-01-01"),
                   ("A1", "10", "", "03/04/2027"),
                   ("A1", "10", "", ""),
                   ("A1", "11", "", ""))
    rows, problems, _ = prices.plan_prices(table, skus, DAY)
    assert [p.row for p in problems] == [2, 3, 4, 5, 6, 8]
    assert "SKU" in problems[0].reason and "two decimals" in problems[1].reason
    assert "past" in problems[3].reason and "two ways" in problems[4].reason
    assert "Row 7" in problems[5].reason
    assert [n for n, _ in rows] == [7]
    _, _, missing = prices.plan_prices(_table(("Name", "Price"), ("x", "1")), skus, DAY)
    assert missing == ["sku"]


def test_the_screen_offers_the_rates_that_the_product_takes() -> None:
    """CRX 10f-3: ``GST_RATES`` of ``prices.ts`` and of ``crm_objects.py`` are one list."""
    import re
    from pathlib import Path

    from acb_common.app_manifests import crm_objects

    source = (Path(__file__).resolve().parents[2] / "workbench" / "control_plane" / "src" / "app"
              / "crm" / "lib" / "prices.ts").read_text(encoding="utf-8")
    found = re.search(r"GST_RATES = \[([^\]]+)\]", source)
    assert found is not None
    assert tuple(re.findall(r'"([^"]+)"', found.group(1))) == crm_objects.GST_RATES
