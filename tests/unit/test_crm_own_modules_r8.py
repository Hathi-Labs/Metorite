"""R8 — the modules that a company makes (CRX-1a, task 2734).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "Modules, the
build rows" and "CRX-1a build notes". Code: ``packages_store.add_org_object``
and ``ensure_system_package``, and ``routes/crm/own_modules.py``. The hermetic
half is ``test_crm_own_modules.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real ``/crm``
router:

1. An admin makes a module, and a member with no admin right adds, reads and
   edits its records. The newest record is first.
2. Two creates at once give two modules.
3. A changed ``crm_objects.MANIFEST`` keeps the modules and their records, and
   ``/crm/products`` still answers: for an org with modules and for an org
   with none. The read of products takes no lock, also in an org with modules.
4. Company B reads none of it, and no contact of B goes on a record of A.
5. Flag off gives 404 on each path. A member who is not an admin gets 403. A
   Mirror org gets 409 on each write.
6. A refusal (a taken name, a full org, a bad name) leaves nothing behind.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Mutations that turn this file red** (R7), each tried on 2026-12-10:

* M1 ``_sync_system``: sync the code objects only -> 3 and 2;
* M2 ``ensure_system_package``: hash the whole stored manifest -> 3 (the lock);
* M3 ``_sync_system``: read the row with no ``FOR UPDATE`` -> 2;
* M4 ``_sync_system``: no SAVEPOINT, or one that starts after the INSERT -> 6;
* M5 ``find``: no check of the flag -> 5;
* M6 ``list_records``: no sort -> 1;
* M7 ``_checked_contact``: no read of the contact -> 4;
* M8 ``edit_record``: no ``assert_writable`` -> 5.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import copy
import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_product_r8 import (
    OWNER,
    PRINTER,
    _admin,
    _anchor_id,
    _anchor_rows,
    _app_dsn,
    _bound,
    _call,
    _drop_anchor,
    _in_org,
    _member,
    _scalar,
    _set_mode,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

#: A member of both orgs' lists, for ``owner_email``.
COLLEAGUE = "colleague@crx1a-r8.test"
MODULES = "/crm/modules"


@pytest.fixture
def ns(promoted, monkeypatch):
    """The promoted catalog with the CRM, the products and the modules on,
    cleaned after each test. Each org is Native and lets every member in."""
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    settings = get_settings()
    monkeypatch.setattr(settings, "crm_products_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "crm_modules_orgs", "*", raising=False)
    orgs = (promoted.org_a, promoted.org_b)

    def wipe(c: Any) -> None:
        for org in orgs:
            c.execute(text("DELETE FROM apps WHERE organization_id = CAST(:o AS uuid) "
                           "AND owner_email = :w"), {"o": org, "w": OWNER})
            c.execute(text("DELETE FROM crm_contacts WHERE organization_id = CAST(:o AS uuid) "
                           "AND last_name = 'Crx1a'"), {"o": org})
            c.execute(text("DELETE FROM crm_settings WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})

    with promoted.admin_engine.begin() as c:
        wipe(c)
        for org in orgs:
            c.execute(text(
                "INSERT INTO crm_settings (organization_id, mode, access) "
                "VALUES (CAST(:o AS uuid), 'native', 'everyone')"), {"o": org})
    yield promoted
    with promoted.admin_engine.begin() as c:
        wipe(c)


# ── The helpers ─────────────────────────────────────────────────────────────


async def _make(ns: Any, org: str, name: str, **more: Any) -> dict[str, Any]:
    r = await _call(ns, _admin(org), "POST", MODULES, {"name": name, **more})
    assert r.status_code == 201, r.text
    return r.json()


async def _add(ns: Any, org: str, module: str, name: str, **more: Any) -> dict[str, Any]:
    r = await _call(ns, _member(org), "POST", f"{MODULES}/{module}/records",
                    {"name": name, **more})
    assert r.status_code == 201, r.text
    return r.json()["record"]


async def _names(ns: Any, org: str, path: str) -> list[str]:
    r = await _call(ns, _member(org), "GET", path)
    assert r.status_code == 200, r.text
    return [row["name"] for row in r.json()["rows"]]


async def _listed(ns: Any, org: str) -> dict[str, dict[str, Any]]:
    r = await _call(ns, _member(org), "GET", MODULES)
    assert r.status_code == 200, r.text
    return {m["label"]: m for m in r.json()}


def _manifest(ns: Any, org: str) -> dict[str, Any]:
    found = _scalar(ns, "SELECT manifest::text FROM apps WHERE organization_id = CAST(:o AS uuid) "
                        "AND owner_email = :w", o=org, w=OWNER)
    return json.loads(found) if found else {}


def _object_names(ns: Any, org: str) -> list[str]:
    return [str(o["name"]) for o in _manifest(ns, org).get("objects", [])]


def _stored_objects(ns: Any, org: str) -> dict[str, str]:
    """Each Studio object of the crm package of *org* -> who made it."""
    with ns.admin_engine.connect() as c:
        return {str(n): str(w) for n, w in c.execute(text(
            "SELECT o.name, o.created_by FROM studio_objects o JOIN apps a ON a.id = o.package_id "
            "WHERE a.organization_id = CAST(:o AS uuid) AND a.owner_email = :w"),
            {"o": org, "w": OWNER}).all()}


def _row_version(ns: Any, org: str) -> str:
    """The transaction that wrote the anchor row last. Any UPDATE changes it."""
    return str(_scalar(ns, "SELECT xmin::text FROM apps WHERE organization_id = CAST(:o AS uuid) "
                           "AND owner_email = :w", o=org, w=OWNER))


def _waiting(ns: Any) -> int:
    """The sessions of this database that wait for a lock now."""
    return int(_scalar(ns, "SELECT count(*) FROM pg_stat_activity "
                           "WHERE datname = current_database() AND wait_event_type = 'Lock'"))


def _contact(ns: Any, org: str, first: str) -> str:
    with ns.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO crm_contacts (organization_id, first_name, last_name) "
            "VALUES (CAST(:o AS uuid), :f, 'Crx1a') RETURNING id"), {"o": org, "f": first}).scalar())


def _add_member(ns: Any, org: str, email: str) -> None:
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) ON CONFLICT DO NOTHING"),
            {"e": email, "o": org})


def _entry(label: str) -> dict[str, Any]:
    from gateway.routes.crm import own_modules

    return own_modules.module_entry(own_modules.ModuleIn(name=label))


# ── 1. A module and its records ─────────────────────────────────────────────


async def test_r8_an_admin_makes_a_module_and_a_member_works_in_it(ns, app_engine) -> None:
    made = await _make(ns, ns.org_a, "  Event   sign-up ",
                       fields=[{"label": "Company size", "type": "number"},
                               {"label": "Work email", "type": "email"},
                               {"label": "आकार", "type": "text"}],
                       stages=["Asked", "Booked", "Came"])
    module = made["api_name"]
    assert module.startswith("m_") and len(module) == 14
    assert made["label"] == "Event sign-up" and made["own"] is True
    assert made["stages"] == ["Asked", "Booked", "Came"]
    assert [(f["key"], f["label"], f["type"]) for f in made["field_defs"]] == [
        ("stage", "Stage", "select"), ("contact", "Contact", "lookup"),
        ("answers", "Answers", "textarea"), ("company_size", "Company size", "number"),
        ("work_email", "Work email", "email"), ("field", "आकार", "text")]

    one = await _add(ns, ns.org_a, module, "Asha",
                     fields={"company_size": 12, "work_email": "ASHA@Example.com"})
    assert one["fields"] == {"stage": "Asked", "company_size": 12,
                             "work_email": "asha@example.com"}
    assert one["module"] == module and one["ext_created_at"].endswith("Z")
    path = f"{MODULES}/{module}/records/{one['id']}"

    moved = await _call(ns, _member(ns.org_a), "PATCH", path, {
        "name": "Asha Rao", "fields": {"stage": "Booked", "company_size": None}})
    assert moved.status_code == 200, moved.text
    page = (await _call(ns, _member(ns.org_a), "GET", path)).json()
    assert page["record"]["name"] == "Asha Rao"
    assert page["record"]["fields"] == {"stage": "Booked", "work_email": "asha@example.com"}
    assert page["record"]["ext_created_at"] == one["ext_created_at"], "an edit keeps the time"
    assert page["module"]["label"] == "Event sign-up" and page["links"] == {}

    for tail, want in (("timeline", {"entries": [], "has_more": None}),
                       ("timeline?offset=0", {"entries": [], "has_more": False})):
        line = await _call(ns, _member(ns.org_a), "GET", f"{path}/{tail}")
        assert (line.status_code, line.json()) == (200, want)

    listed = await _listed(ns, ns.org_a)
    assert listed["Event sign-up"]["count"] == 1 and listed["Event sign-up"]["own"] is True


async def test_r8_the_newest_record_is_first(ns, app_engine) -> None:
    module = (await _make(ns, ns.org_a, "Visits"))["api_name"]
    wanted = [f"Visit {i}" for i in range(6)]
    for name in wanted:
        await _add(ns, ns.org_a, module, name)
    records = f"{MODULES}/{module}/records"
    assert await _names(ns, ns.org_a, records) == wanted[::-1]
    assert await _names(ns, ns.org_a, f"{records}?dir=asc") == wanted
    assert await _names(ns, ns.org_a, f"{records}?sort=name&dir=asc") == wanted
    assert await _names(ns, ns.org_a, f"{records}?page=2&page_size=4") == wanted[:2][::-1]
    total = (await _call(ns, _member(ns.org_a), "GET", f"{records}?page_size=1")).json()["total"]
    assert total == 6
    bad = await _call(ns, _member(ns.org_a), "GET", f"{records}?sort=ext_modified_at")
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "sort_unknown"


async def test_r8_the_list_filters(ns, app_engine) -> None:
    _add_member(ns, ns.org_a, COLLEAGUE)
    module = (await _make(ns, ns.org_a, "Calls", fields=[{"label": "Amount", "type": "number"}],
                          ))["api_name"]
    await _add(ns, ns.org_a, module, "First call", owner_email=COLLEAGUE.upper())
    await _add(ns, ns.org_a, module, "Second call", fields={"stage": "Done"})
    records = f"{MODULES}/{module}/records"
    assert await _names(ns, ns.org_a, f"{records}?q=first") == ["First call"]
    assert await _names(ns, ns.org_a, f"{records}?custom.stage=Done") == ["Second call"]
    assert await _names(ns, ns.org_a, f"{records}?custom.stage.in=New,Done") == [
        "Second call", "First call"]
    assert await _names(ns, ns.org_a, f"{records}?owner={COLLEAGUE}") == ["First call"]
    assert len(await _names(ns, ns.org_a, f"{records}?custom.gone=x")) == 2
    for query in ("custom.amount=1", "updated_from=2026-01-01", "field.amount=1"):
        r = await _call(ns, _member(ns.org_a), "GET", f"{records}?{query}")
        assert r.status_code == 422, (query, r.text)
        assert r.json()["detail"]["code"] == "filter_not_supported"


@pytest.mark.parametrize(("body", "code", "field"), [
    ({"name": " "}, "name_invalid", "name"),
    ({"name": "x", "fields": {"gone": 1}}, "field_unknown", "gone"),
    ({"name": "x", "fields": {"added_at": "2026-01-01T00:00:00Z"}}, "field_unknown", "added_at"),
    ({"name": "x", "fields": {"stage": "Lost"}}, "field_invalid", "stage"),
    ({"name": "x", "fields": {"mail": "not mail"}}, "field_invalid", "mail"),
    ({"name": "x", "owner_email": "stranger@elsewhere.test"}, "owner_not_member", "owner_email"),
    ({"name": "x", "fields": {"contact": "not-an-id"}}, "contact_not_found", "contact"),
    ({"name": "x", "fields": {"contact": {"id": str(uuid.UUID(int=7))}}},
     "contact_not_found", "contact"),
])
async def test_r8_a_bad_record_is_422_and_writes_nothing(
        ns, app_engine, body: dict[str, Any], code: str, field: str) -> None:
    module = (await _make(ns, ns.org_a, "Leaflets",
                          fields=[{"label": "Mail", "type": "email"}]))["api_name"]
    kept = await _add(ns, ns.org_a, module, "kept")
    for method, tail in (("POST", ""), ("PATCH", f"/{kept['id']}")):
        r = await _call(ns, _member(ns.org_a), method, f"{MODULES}/{module}/records{tail}", body)
        assert r.status_code == 422, r.text
        assert (r.json()["detail"]["code"], r.json()["detail"]["field"]) == (code, field)
        assert "`" not in r.json()["detail"]["message"], "a member reads a label and no key"
    assert await _names(ns, ns.org_a, f"{MODULES}/{module}/records") == ["kept"]


async def test_r8_a_record_always_holds_its_name_and_its_stage(ns, app_engine) -> None:
    module = (await _make(ns, ns.org_a, "Repairs"))["api_name"]
    one = await _add(ns, ns.org_a, module, "Pump")
    path = f"{MODULES}/{module}/records/{one['id']}"
    for body in ({"name": None}, {"fields": {"stage": None}}):
        r = await _call(ns, _member(ns.org_a), "PATCH", path, body)
        assert r.status_code == 422, r.text
    assert (await _call(ns, _member(ns.org_a), "PATCH", path, {})).status_code == 200


async def test_r8_a_record_links_to_one_contact(ns, app_engine) -> None:
    asha = _contact(ns, ns.org_a, "Asha")
    module = (await _make(ns, ns.org_a, "Sign-ups"))["api_name"]
    one = await _add(ns, ns.org_a, module, "Row", fields={"contact": {"id": asha, "name": "x"}})
    assert one["fields"]["contact"] == {"id": asha, "name": "Asha Crx1a"}
    path = f"{MODULES}/{module}/records/{one['id']}"
    page = (await _call(ns, _member(ns.org_a), "GET", path)).json()
    assert page["links"]["contact"]["entity"] == "contacts"
    assert page["links"]["contact"]["id"] == asha
    rows = (await _call(ns, _member(ns.org_a), "GET", f"{MODULES}/{module}/records")).json()["rows"]
    assert rows[0]["fields"]["contact"]["name"] == "Asha Crx1a"
    # A plain id works too, and a null clears the link.
    same = await _call(ns, _member(ns.org_a), "PATCH", path, {"fields": {"contact": asha}})
    assert same.status_code == 200, same.text
    clear = await _call(ns, _member(ns.org_a), "PATCH", path, {"fields": {"contact": None}})
    assert clear.status_code == 200 and "contact" not in clear.json()["record"]["fields"]


async def test_r8_the_module_names_its_maker_and_writes_one_history_row(ns, app_engine) -> None:
    made = await _make(ns, ns.org_a, "Warranty")
    who = _stored_objects(ns, ns.org_a)
    assert who == {"product": OWNER, made["api_name"]: _admin(ns.org_a).email}
    with ns.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT action, reversible, actor_email, summary, after->>'name' FROM crm_change_log "
            "WHERE organization_id = CAST(:o AS uuid) AND area = 'module' AND entity_id = :e"),
            {"o": ns.org_a, "e": made["api_name"]}).all()
    assert [tuple(r) for r in rows] == [
        ("create", False, _admin(ns.org_a).email, 'Made the module "Warranty"', "Warranty")]


# ── 2. Two creates at once ──────────────────────────────────────────────────


async def test_r8_two_creates_that_wait_for_one_row_both_stay(
        ns, app_engine, monkeypatch) -> None:
    """Both creates pass the INSERT and then wait for the anchor row. The one
    that gets it last reads the manifest again, so it keeps the module of the
    first. With no ``FOR UPDATE`` each one builds its manifest from the read
    before the wait, and the last one drops the first module (M3)."""
    from gateway.studio import packages_store as store

    # A box under load must not turn the wait into a busy answer.
    monkeypatch.setattr(store, "ROW_LOCK_WAIT_MS", 15_000)

    # Made here, because the first import of the routes takes seconds.
    entries = [_entry("First"), _entry("Second")]

    async def make(entry: dict[str, Any]) -> None:
        await _bound(ns.org_a, lambda db: store.add_org_object(db, "a@crx1a.test", "crm", entry))

    async with tenant_engine_scope(_app_dsn(ns)):
        await _bound(ns.org_a, lambda db: store.ensure_system_package(db, "crm"))
        with ns.admin_engine.connect() as c, c.begin() as held:
            c.execute(text("SELECT 1 FROM apps WHERE organization_id = CAST(:o AS uuid) "
                           "AND owner_email = :w FOR UPDATE"), {"o": ns.org_a, "w": OWNER})
            tasks = [asyncio.create_task(make(entry)) for entry in entries]
            for _ in range(100):
                await asyncio.sleep(0.1)
                if _waiting(ns) >= 2:
                    break
            assert _waiting(ns) >= 2, "the two creates did not wait for the row"
            held.rollback()
        await asyncio.wait_for(asyncio.gather(*tasks), 30)
    assert set(await _listed(ns, ns.org_a)) == {"First", "Second"}
    assert len(_object_names(ns, ns.org_a)) == 3


async def test_r8_two_requests_at_once_give_two_modules(ns, app_engine) -> None:
    """Through the routes, in an org that has no anchor row yet."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    from tests.unit._crm_app import crm_app

    user = _admin(ns.org_b)

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = crm_app()
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with (tenant_engine_scope(_app_dsn(ns)),
                    httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                      base_url="http://crm.test") as client):
            async def make(name: str) -> int:
                for _ in range(5):
                    r = await client.post(MODULES, json={"name": name})
                    if r.status_code != 503:  # busy: the answer says to try again
                        return r.status_code
                return r.status_code

            assert await asyncio.gather(make("North"), make("South")) == [201, 201]
    finally:
        release_tenant(scope)
    assert set(await _listed(ns, ns.org_b)) == {"North", "South"}
    assert _anchor_rows(ns, ns.org_b) == 1
    assert (await _call(ns, _member(ns.org_b), "GET", "/crm/products")).status_code == 200


# ── 3. The products of the code still answer ────────────────────────────────


def _next_release() -> dict[str, Any]:
    """The system manifest of a later release: one more product field and one
    more code object."""
    from acb_common.app_manifests import crm_objects

    doc = copy.deepcopy(crm_objects.MANIFEST)
    doc["objects"][0]["fields"].append({"key": "brand", "type": "text", "label": "Brand"})
    doc["objects"].append({"name": "brand_page", "label": "Brand page", "fields": [
        {"key": "name", "type": "text", "label": "Name", "required": True}]})
    return doc


async def test_r8_a_new_release_keeps_the_modules_and_the_products_answer(
        ns, app_engine, monkeypatch) -> None:
    """The one repair that can break a live feature, both ways: org A has
    modules, and org B has none."""
    from gateway.studio import packages_store as store

    first = (await _make(ns, ns.org_a, "Alpha"))["api_name"]
    second = (await _make(ns, ns.org_a, "Beta"))["api_name"]
    kept = await _add(ns, ns.org_a, first, "kept")
    for org in (ns.org_a, ns.org_b):
        sold = await _call(ns, _admin(org), "POST", "/crm/products", PRINTER)
        assert sold.status_code == 201, sold.text

    monkeypatch.setattr(store, "SYSTEM_MANIFESTS", {"crm": _next_release()})
    for org in (ns.org_a, ns.org_b):
        r = await _call(ns, _member(org), "GET", "/crm/products")
        assert r.status_code == 200, r.text
        assert [p["sku"] for p in r.json()["products"]] == [PRINTER["sku"]]
        assert _scalar(ns, "SELECT count(*) FROM studio_object_fields f JOIN studio_objects o "
                           "ON o.id = f.object_id JOIN apps a ON a.id = o.package_id "
                           "WHERE a.organization_id = CAST(:o AS uuid) AND f.key = 'brand'",
                       o=org) == 1, "the new release reached the org"
    assert _object_names(ns, ns.org_a) == ["product", "brand_page", first, second]
    assert _object_names(ns, ns.org_b) == ["product", "brand_page"]
    assert set(_stored_objects(ns, ns.org_a)) == {"product", "brand_page", first, second}
    assert await _names(ns, ns.org_a, f"{MODULES}/{first}/records") == ["kept"]
    again = await _call(ns, _member(ns.org_a), "PATCH",
                        f"{MODULES}/{first}/records/{kept['id']}", {"name": "still kept"})
    assert again.status_code == 200, again.text
    # A module made after the release sits beside them.
    await _make(ns, ns.org_a, "Gamma")
    assert set(await _listed(ns, ns.org_a)) == {"Alpha", "Beta", "Gamma"}
    assert (await _call(ns, _member(ns.org_a), "GET", "/crm/products")).status_code == 200


#: One value for each field type that a module takes.
VALUES: dict[str, Any] = {
    "text": "a", "longText": "b\nc", "number": 3, "money": {"minor": 100, "currency": "INR"},
    "date": "2026-12-10", "datetime": "2026-12-10T10:00:00Z", "checkbox": True,
    "email": "a@example.com", "phone": "+919876543210", "url": "https://example.com/x",
    "person": COLLEAGUE, "rating": 4,
}


async def test_r8_a_module_with_each_field_type_syncs_again(ns, app_engine, monkeypatch) -> None:
    """Each sync plans every stored object again. A type that reads back as
    another spec would give ``field_changed``, and then the org gets 503 on
    ``/crm/products`` at the next change of the manifest."""
    from gateway.routes.crm import own_modules
    from gateway.studio import packages_store as store

    assert set(VALUES) == set(own_modules.FIELD_TYPES)
    made = await _make(ns, ns.org_a, "Each type", fields=[
        {"label": f"My {kind}", "type": kind} for kind in VALUES])
    keys = {d["label"][3:]: d["key"] for d in made["field_defs"] if d["label"].startswith("My ")}
    assert set(keys) == set(VALUES)
    sent = {keys[kind]: value for kind, value in VALUES.items()}
    record = await _add(ns, ns.org_a, made["api_name"], "full", fields=sent)
    assert record["fields"] == {"stage": "New", **sent}

    await _make(ns, ns.org_a, "Another")  # a sync by the next module
    monkeypatch.setattr(store, "SYSTEM_MANIFESTS", {"crm": _next_release()})
    shown = await _call(ns, _member(ns.org_a), "GET", "/crm/products")  # and by a release
    assert shown.status_code == 200, shown.text
    path = f"{MODULES}/{made['api_name']}/records/{record['id']}"
    page = (await _call(ns, _member(ns.org_a), "GET", path)).json()
    assert page["record"]["fields"] == record["fields"]
    assert page["field_defs"] == made["field_defs"]


async def test_r8_an_org_with_no_module_gets_no_write(ns, app_engine) -> None:
    """The change of this slice writes nothing in an org that has products and
    no module: the stored manifest is the manifest of the code."""
    from acb_common.app_manifests import crm_objects

    assert (await _call(ns, _member(ns.org_b), "GET", "/crm/products")).status_code == 200
    before = _row_version(ns, ns.org_b)
    # CRX 10f-1: the price joins only through a prices route (SYSTEM_WAIT_FOR_ROOM),
    # so the stored manifest is the code manifest less the price.
    assert _manifest(ns, ns.org_b) == {**crm_objects.MANIFEST, "objects": [
        o for o in crm_objects.MANIFEST["objects"] if o["name"] not in crm_objects.WAIT_FOR_ROOM]}
    for _ in range(2):
        assert (await _call(ns, _member(ns.org_b), "GET", "/crm/products")).status_code == 200
        assert await _listed(ns, ns.org_b) == {}
    assert _row_version(ns, ns.org_b) == before


async def test_r8_products_take_no_lock_in_an_org_with_a_module(ns, app_engine) -> None:
    """The fast path compares the code part only (M2). Else each read of the
    products of an org with a module would wait for the anchor row."""
    await _make(ns, ns.org_a, "Alpha")
    with ns.admin_engine.connect() as c, c.begin() as held:
        c.execute(text("SELECT 1 FROM apps WHERE organization_id = CAST(:o AS uuid) "
                       "AND owner_email = :w FOR UPDATE"), {"o": ns.org_a, "w": OWNER})
        r = await _call(ns, _member(ns.org_a), "GET", "/crm/products")
        held.rollback()
    assert r.status_code == 200, r.text


async def test_r8_an_org_with_a_module_and_no_product_still_adds_one(ns, app_engine) -> None:
    await _make(ns, ns.org_a, "Alpha")
    empty = await _call(ns, _member(ns.org_a), "GET", "/crm/products")
    assert (empty.status_code, empty.json()["products"]) == (200, [])
    sold = await _call(ns, _member(ns.org_a), "POST", "/crm/products", PRINTER)
    assert sold.status_code == 201, sold.text
    assert set(await _listed(ns, ns.org_a)) == {"Alpha"}


# ── 4. Another company sees nothing ─────────────────────────────────────────


async def test_r8_company_b_sees_nothing_of_company_a(ns, app_engine) -> None:
    module = (await _make(ns, ns.org_a, "Secret"))["api_name"]
    record = await _add(ns, ns.org_a, module, "hidden")
    mine = (await _make(ns, ns.org_b, "Secret"))["api_name"]  # the same name is free in B
    assert mine != module
    listed = await _listed(ns, ns.org_b)
    assert [m["api_name"] for m in listed.values()] == [mine]
    b = _admin(ns.org_b)
    for where in (module, mine):
        path = f"{MODULES}/{where}/records/{record['id']}"
        for method, target, body in (("GET", path, None), ("GET", f"{path}/timeline", None),
                                     ("PATCH", path, {"name": "stolen"})):
            r = await _call(ns, b, method, target, body)
            assert r.status_code == 404, (method, target, r.text)
            assert "hidden" not in r.text
    assert (await _call(ns, b, "GET", f"{MODULES}/{module}/records")).status_code == 404
    put = await _call(ns, b, "POST", f"{MODULES}/{module}/records", {"name": "x"})
    assert put.status_code == 404 and put.json()["detail"]["code"] == "unknown_module"
    assert await _names(ns, ns.org_b, f"{MODULES}/{mine}/records") == []
    assert await _names(ns, ns.org_a, f"{MODULES}/{module}/records") == ["hidden"]

    # The read of slice WF-2c: an id of A resolves to nothing in B.
    from gateway.routes.crm import own_modules

    found = await _in_org(ns, ns.org_b, lambda db: own_modules.read_module(db, module))
    assert found is None
    assert await _in_org(ns, ns.org_a, lambda db: own_modules.read_module(db, module))


async def test_r8_no_door_of_the_studio_reaches_a_module(ns, app_engine, monkeypatch) -> None:
    """The records hold data about people, and the CRM gates are their only
    gates. A member with the Studio and no CRM reads nothing by the id of the
    package. The widest install that the database takes of a package with no
    version is a private draft, and the member reads nothing through it too."""
    from tests.unit.test_crm_product_r8 import _principal

    monkeypatch.setattr(get_settings(), "studio_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*", raising=False)
    module = (await _make(ns, ns.org_a, "Secret"))["api_name"]
    record = await _add(ns, ns.org_a, module, "hidden name")
    pid = _anchor_id(ns, ns.org_a)
    who = _principal("studio.only@crx1a-r8.test", ns.org_a, "feature:studio",
                     "admin:access:manage")

    async def knock() -> None:
        base = f"/studio/packages/{pid}"
        one = f"{base}/objects/{module}/records/{record['id']}/files/{uuid.uuid4()}"
        for method, path, body in (
            ("GET", base, None), ("GET", f"{base}/views?object={module}", None), ("GET", one, None),
            ("POST", f"/studio/apps/{pid}/actions/object:{module}.list", {}),
            ("POST", f"/studio/apps/{pid}/actions/object:{module}.get", {"id": record["id"]}),
            ("POST", f"/studio/apps/{pid}/actions/{module}.list", {}),
        ):
            r = await _call(ns, who, method, path, body, studio=True)
            assert "hidden name" not in r.text, (method, path)
            assert r.status_code >= 400 or "records" not in r.json(), (method, path, r.text)

    await knock()
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO package_install (organization_id, app_id, scope_kind, scope_subject, "
            "installed_by) VALUES (CAST(:o AS uuid), CAST(:a AS uuid), 'private', :w, :w)"),
            {"o": ns.org_a, "a": pid, "w": who.email})
    await knock()

    from gateway.studio import search

    found = await _in_org(ns, ns.org_a, lambda _db: search.search_records(who, "hidden", 10))
    assert found == []


async def test_r8_a_contact_of_company_b_goes_on_no_record_of_a(ns, app_engine) -> None:
    theirs = _contact(ns, ns.org_b, "Bina")
    module = (await _make(ns, ns.org_a, "Links"))["api_name"]
    one = await _add(ns, ns.org_a, module, "Row")
    for method, tail, body in (
        ("POST", "", {"name": "x", "fields": {"contact": theirs}}),
        ("PATCH", f"/{one['id']}", {"fields": {"contact": {"id": theirs}}}),
    ):
        r = await _call(ns, _member(ns.org_a), method, f"{MODULES}/{module}/records{tail}", body)
        assert r.status_code == 422, r.text
        assert r.json()["detail"]["code"] == "contact_not_found" and "Bina" not in r.text


async def test_r8_a_record_of_one_module_is_not_in_another(ns, app_engine) -> None:
    left = (await _make(ns, ns.org_a, "Left"))["api_name"]
    right = (await _make(ns, ns.org_a, "Right"))["api_name"]
    record = await _add(ns, ns.org_a, left, "x")
    r = await _call(ns, _member(ns.org_a), "GET", f"{MODULES}/{right}/records/{record['id']}")
    assert r.status_code == 404, r.text


# ── 5. The gates ────────────────────────────────────────────────────────────


async def test_r8_with_the_flag_off_each_path_is_404_and_the_modules_stay(
        ns, app_engine, monkeypatch) -> None:
    module = (await _make(ns, ns.org_a, "Alpha"))["api_name"]
    record = await _add(ns, ns.org_a, module, "kept")
    path = f"{MODULES}/{module}/records"
    monkeypatch.setattr(get_settings(), "crm_modules_orgs", str(ns.org_b), raising=False)
    for method, target, body in (
        ("POST", MODULES, {"name": "Late"}), ("POST", path, {"name": "x"}),
        ("GET", path, None), ("GET", f"{path}/{record['id']}", None),
        ("GET", f"{path}/{record['id']}/timeline", None),
        ("PATCH", f"{path}/{record['id']}", {"name": "x"}),
    ):
        r = await _call(ns, _admin(ns.org_a), method, target, body)
        assert r.status_code == 404, (method, target, r.text)
    assert await _listed(ns, ns.org_a) == {}
    assert (await _call(ns, _member(ns.org_a), "GET", "/crm/products")).status_code == 200
    monkeypatch.setattr(get_settings(), "crm_modules_orgs", "*", raising=False)
    assert await _names(ns, ns.org_a, path) == ["kept"]


async def test_r8_a_member_who_is_not_an_admin_makes_no_module(ns, app_engine) -> None:
    r = await _call(ns, _member(ns.org_a), "POST", MODULES, {"name": "Mine"})
    assert r.status_code == 403, r.text
    assert _anchor_rows(ns, ns.org_a) == 0


async def test_r8_a_mirror_org_reads_and_cannot_write(ns, app_engine) -> None:
    module = (await _make(ns, ns.org_a, "Alpha"))["api_name"]
    record = await _add(ns, ns.org_a, module, "kept")
    path = f"{MODULES}/{module}/records"
    _set_mode(ns, ns.org_a, "mirror")
    for method, target, body in (
        ("POST", MODULES, {"name": "Late"}), ("POST", path, {"name": "x"}),
        ("PATCH", f"{path}/{record['id']}", {"name": "x"}),
    ):
        r = await _call(ns, _admin(ns.org_a), method, target, body)
        assert r.status_code == 409, (method, target, r.text)
        assert r.json()["detail"]["code"] == "mirror_mode_module"
    assert await _names(ns, ns.org_a, path) == ["kept"]
    assert list(_stored_objects(ns, ns.org_a)) and len(_stored_objects(ns, ns.org_a)) == 2


async def test_r8_an_imported_module_takes_no_new_record(ns, app_engine) -> None:
    for name in ("Products", "m_000000000000", "m_ not a name!"):
        r = await _call(ns, _member(ns.org_a), "POST", f"{MODULES}/{name}/records", {"name": "x"})
        assert r.status_code == 404, r.text
    r = await _call(ns, _member(ns.org_a), "GET", f"{MODULES}/m_NOT/records")
    assert r.status_code == 404, r.text


# ── 6. A refusal leaves nothing behind ──────────────────────────────────────


@pytest.mark.parametrize("name", ["event sign-up", "EVENT  SIGN-UP", "Leads", "deals",
                                  "Contact", "Companies"])
async def test_r8_a_name_that_the_crm_has_is_409(ns, app_engine, name: str) -> None:
    await _make(ns, ns.org_a, "Event sign-up")
    before = _manifest(ns, ns.org_a)
    r = await _call(ns, _admin(ns.org_a), "POST", MODULES, {"name": name})
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "module_name_taken"
    assert _manifest(ns, ns.org_a) == before


async def test_r8_a_full_org_is_409_and_nothing_changes(ns, app_engine, monkeypatch) -> None:
    from gateway.studio import objects_store
    from gateway.studio import packages_store as store

    await _make(ns, ns.org_a, "Alpha")
    before, rows = _manifest(ns, ns.org_a), _row_version(ns, ns.org_a)
    for module, name, value in (
        (store, "MAX_ORG_OBJECTS", 1),
        (objects_store, "MAX_HOT_PER_ORG", 4),  # product 1 and Alpha 3 fill it
        (store, "MAX_MANIFEST_BYTES", len(json.dumps(before)) + store.ORG_MANIFEST_ROOM),
    ):
        with monkeypatch.context() as patched:
            patched.setattr(module, name, value)
            r = await _call(ns, _admin(ns.org_a), "POST", MODULES, {"name": "Beta"})
            assert r.status_code == 409, (name, r.text)
            assert r.json()["detail"]["code"] == "module_no_room", name
            shown = await _call(ns, _member(ns.org_a), "GET", "/crm/products")
            assert shown.status_code == 200, (name, shown.text)
    assert (_manifest(ns, ns.org_a), _row_version(ns, ns.org_a)) == (before, rows)
    await _make(ns, ns.org_a, "Beta")


async def test_r8_a_refusal_that_a_caller_catches_leaves_no_half(ns, app_engine,
                                                                 monkeypatch) -> None:
    """A later slice makes a module inside a longer transaction. When it catches
    the refusal and commits, the manifest names no object that is not there."""
    from gateway.studio import objects_store
    from gateway.studio import packages_store as store

    await _make(ns, ns.org_a, "Alpha")
    before = _manifest(ns, ns.org_a)
    monkeypatch.setattr(objects_store, "MAX_HOT_PER_ORG", 4)

    async def catch(db: Any) -> None:
        with pytest.raises(objects_store.ObjectsOutOfSync):
            await store.add_org_object(db, "a@crx1a.test", "crm", _entry("Beta"))

    await _in_org(ns, ns.org_a, catch)
    assert _manifest(ns, ns.org_a) == before
    assert (await _call(ns, _member(ns.org_a), "GET", "/crm/products")).status_code == 200

    # A new org whose FIRST sync is refused keeps no bare row. The fast path
    # would read such a row as in sync, and the org would get 503 for ever.
    async def first(db: Any) -> None:
        with pytest.raises(objects_store.ObjectsOutOfSync):
            await store.ensure_system_package(db, "crm")

    monkeypatch.setattr(objects_store, "MAX_HOT_PER_ORG", 0)
    await _in_org(ns, ns.org_b, first)
    assert _anchor_rows(ns, ns.org_b) == 0


@pytest.mark.parametrize(("body", "code", "field"), [
    ({"name": "#ffffff"}, "name_invalid", "name"),
    ({"name": "Ok", "fields": [{"label": "Password", "type": "text"}]}, "field_invalid", "Password"),
    ({"name": "Ok", "stages": ["#123"]}, "stage_invalid", "stages"),
    ({"name": "Ok", "fields": [{"label": "Colour", "type": "select"}]}, "field_invalid", "Colour"),
])
async def test_r8_a_bad_name_or_field_is_a_plain_422_and_makes_nothing(
        ns, app_engine, body: dict[str, Any], code: str, field: str) -> None:
    r = await _call(ns, _admin(ns.org_a), "POST", MODULES, body)
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert (detail["code"], detail["field"]) == (code, field)
    assert "manifest" not in detail["message"].lower() and "$" not in detail["message"]
    assert _anchor_rows(ns, ns.org_a) == 0


async def test_r8_the_anchor_row_of_products_is_the_one_of_the_modules(ns, app_engine) -> None:
    _drop_anchor(ns, ns.org_a)
    await _make(ns, ns.org_a, "Alpha")
    pid = _anchor_id(ns, ns.org_a)
    await _call(ns, _member(ns.org_a), "GET", "/crm/products")
    assert _anchor_id(ns, ns.org_a) == pid and _anchor_rows(ns, ns.org_a) == 1


@pytest.mark.parametrize("sql", ["_SYSTEM_ID_SQL", "_SYSTEM_GET_SQL"])
async def test_r8_the_read_of_the_package_names_the_org_with_no_rls(
        ns, app_engine, sql: str) -> None:
    """The owner role passes row level security, so only the filter of the
    statement keeps the row of another company out."""
    from gateway.studio import packages_store as store

    for org in (ns.org_a, ns.org_b):
        await _make(ns, org, "Theirs")
    assert _anchor_id(ns, ns.org_a) != _anchor_id(ns, ns.org_b)
    with ns.admin_engine.connect() as c:
        seen = c.execute(text("SELECT count(*) FROM apps WHERE owner_email = 'system:crm'"))
        assert seen.scalar_one() >= 2, "the session reads each company"
        for org in (ns.org_a, ns.org_b):
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            rows = c.execute(text(getattr(store, sql)), {"owner": "system:crm"}).all()
            assert [r[0] for r in rows] == [_anchor_id(ns, org)]


async def test_r8_a_record_page_gives_no_count_of_the_module(ns, app_engine) -> None:
    """The page does not count the records, so it never says 0."""
    module = (await _make(ns, ns.org_a, "Repairs", stages=["New", "Done"]))["api_name"]
    record = await _add(ns, ns.org_a, module, "one")
    path = f"{MODULES}/{module}/records"
    for method, at, body in (("GET", f"{path}/{record['id']}", None),
                             ("PATCH", f"{path}/{record['id']}", {"name": "two"}),
                             ("POST", path, {"name": "three"})):
        r = await _call(ns, _member(ns.org_a), method, at, body)
        assert r.status_code in (200, 201), r.text
        assert r.json()["module"]["label"] == "Repairs" and "count" not in r.json()["module"]
    r = await _call(ns, _admin(ns.org_a), "PATCH", f"{MODULES}/{module}", {"stages": ["Done", "New"]})
    assert r.status_code == 200 and "count" not in r.json()
    r = await _call(ns, _member(ns.org_a), "GET", MODULES)
    assert {m["label"]: m["count"] for m in r.json()}["Repairs"] == 2, "the list counts"


# ── 7. The stages (review of CRX-1a, P2-1) ──────────────────────────────────


def _stage_options(ns: Any, org: str, module: str) -> tuple[list[str], list[str]]:
    """The stages of *module* in the stored field, and in the stored manifest."""
    stored = _scalar(ns, "SELECT f.spec->>'options' FROM studio_object_fields f "
                         "JOIN studio_objects o ON o.id = f.object_id JOIN apps a "
                         "ON a.id = o.package_id WHERE a.organization_id = CAST(:o AS uuid) "
                         "AND o.name = :m AND f.key = 'stage'", o=org, m=module)
    kept = next(o for o in _manifest(ns, org)["objects"] if o["name"] == module)
    return json.loads(stored), next(f for f in kept["fields"] if f["key"] == "stage")["options"]


async def test_r8_an_admin_adds_a_stage_and_changes_the_order(ns, app_engine, monkeypatch) -> None:
    from gateway.studio import packages_store as store

    module = (await _make(ns, ns.org_a, "Repairs", stages=["New", "Done"]))["api_name"]
    other = (await _make(ns, ns.org_a, "Other", stages=["New", "Done"]))["api_name"]
    old = await _add(ns, ns.org_a, module, "old", fields={"stage": "Done"})
    wanted = ["Asked", "New", "Waiting", "Done"]
    r = await _call(ns, _admin(ns.org_a), "PATCH", f"{MODULES}/{module}", {"stages": wanted})
    assert r.status_code == 200, r.text
    assert r.json()["stages"] == wanted and r.json()["label"] == "Repairs"
    assert _stage_options(ns, ns.org_a, module) == (wanted, wanted), "the two agree"
    assert _stage_options(ns, ns.org_a, other) == (["New", "Done"], ["New", "Done"])

    fresh = await _add(ns, ns.org_a, module, "fresh")
    assert fresh["fields"]["stage"] == "Asked", "the first stage is the one of a new record"
    path = f"{MODULES}/{module}/records"
    moved = await _call(ns, _member(ns.org_a), "PATCH", f"{path}/{old['id']}",
                        {"fields": {"stage": "Waiting"}})
    assert moved.status_code == 200, moved.text
    # The sync of a later module and of a later release still fits.
    await _make(ns, ns.org_a, "Third")
    monkeypatch.setattr(store, "SYSTEM_MANIFESTS", {"crm": _next_release()})
    assert (await _call(ns, _member(ns.org_a), "GET", "/crm/products")).status_code == 200
    assert _stage_options(ns, ns.org_a, module) == (wanted, wanted)
    with ns.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT action, before->'stages', after->'stages' FROM crm_change_log "
            "WHERE organization_id = CAST(:o AS uuid) AND area = 'module' AND entity_id = :e "
            "AND action = 'change'"), {"o": ns.org_a, "e": module}).all()
    assert [tuple(x) for x in rows] == [("change", ["New", "Done"], wanted)]
    same = await _call(ns, _admin(ns.org_a), "PATCH", f"{MODULES}/{module}", {"stages": wanted})
    assert same.status_code == 200, "no change is no error, and no second row"


@pytest.mark.parametrize(("stages", "status", "code"), [
    (["New"], 422, "stage_in_use"), (["New", "Finished"], 422, "stage_in_use"),
    (["New", "Done", " new "], 422, "stage_invalid"), ([], 422, "stage_invalid"),
    (["New", "Done", "x" * 41], 422, "stage_invalid"),
    (["New", "Done", *(f"s{i}" for i in range(19))], 422, "stage_invalid"),
])
async def test_r8_a_stage_never_goes_and_a_bad_one_never_comes(
        ns, app_engine, stages: list[str], status: int, code: str) -> None:
    module = (await _make(ns, ns.org_a, "Repairs", stages=["New", "Done"]))["api_name"]
    r = await _call(ns, _admin(ns.org_a), "PATCH", f"{MODULES}/{module}", {"stages": stages})
    assert (r.status_code, r.json()["detail"]["code"]) == (status, code), r.text
    assert _stage_options(ns, ns.org_a, module) == (["New", "Done"], ["New", "Done"])


async def test_r8_two_admins_who_add_a_stage_lose_neither(ns, app_engine) -> None:
    """The second list was made before the first one landed, so it leaves a
    stage out. The store refuses it under its own lock, and nothing changes."""
    from gateway.studio import objects_store
    from gateway.studio import packages_store as store

    module = (await _make(ns, ns.org_a, "Repairs", stages=["New", "Done"]))["api_name"]

    async def put(stages: list[str]) -> None:
        await _in_org(ns, ns.org_a, lambda db: store.set_org_object_options(
            db, "crm", module, "stage", stages))

    await put(["New", "Done", "Waiting"])
    with pytest.raises(objects_store.OptionGone):
        await put(["New", "Done", "Paid"])
    assert _stage_options(ns, ns.org_a, module)[0] == ["New", "Done", "Waiting"]
    for name, key in (("product", "gst_rate"), (module, "name"), (module, "gone"), ("m_x", "stage")):
        with pytest.raises(store.PackageStoreError):
            await _in_org(ns, ns.org_a, lambda db, n=name, k=key: store.set_org_object_options(
                db, "crm", n, k, ["New", "Done", "Waiting", "More"]))
    with pytest.raises(store.PackageStoreError):
        await _in_org(ns, ns.org_b, lambda db: store.set_org_object_options(
            db, "crm", module, "stage", ["New", "Done", "Waiting", "More"]))
    assert _stage_options(ns, ns.org_a, module)[0] == ["New", "Done", "Waiting"]


async def test_r8_the_stages_have_the_gates_of_a_new_module(ns, app_engine, monkeypatch) -> None:
    module = (await _make(ns, ns.org_a, "Repairs", stages=["New", "Done"]))["api_name"]
    body = {"stages": ["New", "Done", "More"]}
    path = f"{MODULES}/{module}"
    assert (await _call(ns, _member(ns.org_a), "PATCH", path, body)).status_code == 403
    assert (await _call(ns, _admin(ns.org_b), "PATCH", path, body)).status_code == 404
    assert (await _call(ns, _admin(ns.org_a), "PATCH", f"{MODULES}/Products", body)).status_code == 404
    _set_mode(ns, ns.org_a, "mirror")
    mirror = await _call(ns, _admin(ns.org_a), "PATCH", path, body)
    assert (mirror.status_code, mirror.json()["detail"]["code"]) == (409, "mirror_mode_module")
    _set_mode(ns, ns.org_a, "native")
    monkeypatch.setattr(get_settings(), "crm_modules_orgs", "", raising=False)
    assert (await _call(ns, _admin(ns.org_a), "PATCH", path, body)).status_code == 404
    assert _stage_options(ns, ns.org_a, module)[0] == ["New", "Done"]


# ── 8. A delete (review of CRX-1a, P2-2) ────────────────────────────────────


async def test_r8_a_member_deletes_a_record_and_the_history_keeps_it(ns, app_engine) -> None:
    module = (await _make(ns, ns.org_a, "Repairs"))["api_name"]
    gone = await _add(ns, ns.org_a, module, "gone")
    await _add(ns, ns.org_a, module, "kept")
    path = f"{MODULES}/{module}/records/{gone['id']}"
    r = await _call(ns, _member(ns.org_a), "DELETE", path)
    assert (r.status_code, r.content) == (204, b"")
    assert await _names(ns, ns.org_a, f"{MODULES}/{module}/records") == ["kept"]
    for method in ("DELETE", "GET"):
        assert (await _call(ns, _member(ns.org_a), method, path)).status_code == 404
    with ns.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT op, actor, changes->'name'->>'old' FROM studio_record_changes "
            "WHERE record_id = CAST(:r AS uuid) ORDER BY id"), {"r": gone["id"]}).all()
    assert [tuple(x) for x in rows] == [
        ("create", _member(ns.org_a).email, None), ("delete", _member(ns.org_a).email, "gone")]


async def test_r8_a_delete_has_the_gates_of_each_other_write(ns, app_engine, monkeypatch) -> None:
    module = (await _make(ns, ns.org_a, "Repairs"))["api_name"]
    other = (await _make(ns, ns.org_a, "Other"))["api_name"]
    theirs = (await _make(ns, ns.org_b, "Theirs"))["api_name"]
    record = await _add(ns, ns.org_a, module, "kept")
    path = f"{MODULES}/{module}/records/{record['id']}"
    for org, target in ((ns.org_b, path), (ns.org_b, path.replace(module, theirs)),
                        (ns.org_a, path.replace(module, other)),
                        (ns.org_a, path.replace(module, "Products"))):
        assert (await _call(ns, _admin(org), "DELETE", target)).status_code == 404, target
    bad = await _call(ns, _member(ns.org_a), "DELETE", f"{MODULES}/{module}/records/not-an-id")
    assert bad.status_code == 422
    _set_mode(ns, ns.org_a, "mirror")
    mirror = await _call(ns, _member(ns.org_a), "DELETE", path)
    assert (mirror.status_code, mirror.json()["detail"]["code"]) == (409, "mirror_mode_module")
    _set_mode(ns, ns.org_a, "native")
    monkeypatch.setattr(get_settings(), "crm_modules_orgs", "", raising=False)
    assert (await _call(ns, _member(ns.org_a), "DELETE", path)).status_code == 404
    monkeypatch.setattr(get_settings(), "crm_modules_orgs", "*", raising=False)
    assert await _names(ns, ns.org_a, f"{MODULES}/{module}/records") == ["kept"]


# ── 9. A stricter rule of a later release, and a long list (review, P3) ─────


async def test_r8_a_stricter_rule_never_takes_the_products_away(ns, app_engine, monkeypatch) -> None:
    """A later release refuses a text and a field type that a stored module
    holds. The next change of the code must still sync."""
    from acb_common.studio_fields import FieldError
    from acb_common.studio_manifest import ManifestError
    from acb_skills import studio_checks
    from gateway.studio import objects_store
    from gateway.studio import packages_store as store

    module = (await _make(ns, ns.org_a, "Old name", fields=[{"label": "Size", "type": "rating"}]
                          ))["api_name"]
    kept = await _add(ns, ns.org_a, module, "kept", fields={"size": 4})
    real_manifest, real_spec = studio_checks.validate_manifest, objects_store.parse_field_spec

    def stricter(doc: Any, **kw: Any) -> Any:
        bad = [o for o in doc.get("objects", []) if o.get("label") == "Old name"]
        return [*real_manifest(doc, **kw), *([ManifestError(path="$", message="no")] if bad else [])]

    def spec(raw: Any, **kw: Any) -> Any:
        if raw.get("type") == "rating":
            raise FieldError("size", "no rating any more")
        return real_spec(raw, **kw)

    monkeypatch.setattr(studio_checks, "validate_manifest", stricter)
    monkeypatch.setattr(objects_store, "parse_field_spec", spec)
    monkeypatch.setattr(store, "SYSTEM_MANIFESTS", {"crm": _next_release()})
    r = await _call(ns, _member(ns.org_a), "GET", "/crm/products")
    assert r.status_code == 200, r.text
    assert _object_names(ns, ns.org_a) == ["product", "brand_page", module]
    await _make(ns, ns.org_a, "New name")
    path = f"{MODULES}/{module}/records/{kept['id']}"
    again = await _call(ns, _member(ns.org_a), "PATCH", path, {"fields": {"stage": "Done"}})
    assert again.status_code == 200 and again.json()["record"]["fields"]["size"] == 4


async def test_r8_a_refusal_that_is_no_size_is_never_no_room(ns, app_engine, monkeypatch) -> None:
    from gateway.studio import packages_store as store

    await _make(ns, ns.org_a, "Alpha")

    real = store._manifest_text

    def broken(doc: Any) -> str:
        if sum(store.is_org_object(o["name"]) for o in doc.get("objects", ())) > 1:
            raise store.PackageStoreError("The manifest is not valid.")  # the merged one
        return real(doc)

    monkeypatch.setattr(store, "_manifest_text", broken)
    r = await _call(ns, _admin(ns.org_a), "POST", MODULES, {"name": "Beta"})
    assert (r.status_code, r.json()["detail"]["code"]) == (503, "module_not_ready"), r.text


async def test_r8_a_count_that_stops_says_so(ns, app_engine, monkeypatch) -> None:
    from acb_common import studio_query

    module = (await _make(ns, ns.org_a, "Long"))["api_name"]
    for i in range(3):
        await _add(ns, ns.org_a, module, f"r{i}")
    path = f"{MODULES}/{module}/records"
    body = (await _call(ns, _member(ns.org_a), "GET", path)).json()
    assert (body["total"], body["own"], body["label"]) == (3, True, "Long")
    assert "total_at_least" not in body, "an exact total says nothing more"
    monkeypatch.setattr(studio_query, "TOTAL_CAP", 2)
    body = (await _call(ns, _member(ns.org_a), "GET", path)).json()
    assert (body["total"], body["total_at_least"]) == (2, True)
