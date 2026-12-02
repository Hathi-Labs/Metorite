"""The opening-stock loader on a real database (WS-OPS OPM-1d, R8).

Spec: ``project-docs/specs/operations_apps.md`` §5.8 and the §13 row OPM-1d
(task 4611). Code: ``gateway/studio/ops_opening_load.py`` and
``scripts/ops_opening_load.py``. The pure half is ``test_ops_opening_load.py``.

The loader runs as the app role with no BYPASSRLS, so FORCE RLS binds. The
listing installs with the REAL module ``ops_post_stock``. Without the database
every test here SKIPS, and the run reads green. A skip is not a pass::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_ops_opening_load_r8.py -v -rs

**Acceptance (the §13 row OPM-1d).**

a. A dry run of a test file lists each product, facet, location and opening
   entry, with the value in paise, and writes nothing (row counts equal).
b. A real run writes them once, and the cache equals the ledger.
c. A second run writes nothing new (row counts and plan equal).
d. A run that stopped half way is completed by the next run.
e. A location with more lines than one posting holds gets several postings,
   each under the write cap, and a second run writes nothing.
f. The loader refuses a product id that the catalog does not list.
g. An org that ``OPS_APPS_ORGS`` or ``CRM_PRODUCTS_ORGS`` does not list is
   refused, and a refused row writes nothing.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from gateway.studio import logic
from gateway.studio import ops_opening_load as loader
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists  # noqa: F401
from tests.unit._crm_fakes import crm_switch_on
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_ops_listings_r8 import (  # noqa: F401
    ANA,
    REAL,
    TID,
    WRITER,
    ZED,
    _route,
    world,
)
from tests.unit.test_studio_action_door_r8 import _run

pytestmark = _DB_GATE

HEAD = "sku,name,hsn_sac,gst_rate,unit,location,qty,rate\n"
BASE = (
    "BOLT-1,Bolt M6,7318,18,NOS,Main,100,2.50\n"
    "NUT-1,Nut M6,731816,18,NOS,Main,40.5,1.25\n"
    "OIL-1,Oil can,27101981,18,LTR,Bin,10,310.99\n")


@pytest.fixture
def shop(world, monkeypatch):  # noqa: F811
    """Org A has the listing, installed by Ana with the REAL module, and the
    catalog product open. No item, no location."""
    w = world
    monkeypatch.setitem(logic.MODULES, WRITER, REAL)
    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_products_orgs", w.a, raising=False)
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO crm_settings (organization_id, access) "
            "VALUES (CAST(:o AS uuid), 'everyone') "
            "ON CONFLICT (organization_id) DO UPDATE SET access = 'everyone'"), {"o": w.a})
    status, got = _run(w, lambda: _route("create_from_template", w.a, ANA, {"template": TID}))
    assert status == 200, got
    w.pid = str(got["package"]["id"])
    yield w
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM apps WHERE organization_id = CAST(:o AS uuid) "
                       "AND owner_email = 'system:crm'"), {"o": w.a})
        c.execute(text("DELETE FROM crm_settings WHERE organization_id = CAST(:o AS uuid)"),
                  {"o": w.a})


def _counts(w: Any) -> dict[str, int]:
    """The rows of each object of org A: the catalog and the listing."""
    with w.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT o.name, count(r.id) FROM studio_objects o "
            "JOIN apps a ON a.id = o.package_id "
            "LEFT JOIN studio_records r ON r.object_id = o.id "
            "WHERE a.organization_id = CAST(:o AS uuid) GROUP BY o.name"), {"o": w.a}).all()
    return {str(n): int(k) for n, k in rows}


def _ledger(w: Any) -> list[dict[str, Any]]:
    with w.p.admin_engine.connect() as c:
        return [dict(r[0]) for r in c.execute(text(
            "SELECT r.data FROM studio_records r JOIN studio_objects o ON o.id = r.object_id "
            "WHERE o.package_id = CAST(:p AS uuid) AND o.name = 'stock_ledger' "
            "ORDER BY r.data->>'entry_no'"), {"p": w.pid}).all()]


def _run_load(w: Any, csv_text: str, *, dry: bool, org: str | None = None,
              check: bool = True) -> loader.Plan:
    rows = loader.parse(csv_text)
    return _run(w, lambda: loader.load(org or w.a, ANA, rows, dry_run=dry, checked=check))


# ── a. The dry run ────────────────────────────────────────────────────────


def test_r8_a_dry_run_lists_the_plan_and_writes_nothing(shop) -> None:
    w = shop
    before = _counts(w)
    plan = _run_load(w, HEAD + BASE, dry=True)
    assert _counts(w) == before
    assert plan.dry is True
    assert [p["sku"] for p in plan.products] == ["BOLT-1", "NUT-1", "OIL-1"]
    assert {p["state"] for p in plan.products + plan.facets + plan.locations} == {"create"}
    assert [x["name"] for x in plan.locations] == ["Main", "Bin"]
    assert [(o["sku"], o["location"], o["value_paise"]) for o in plan.openings] == [
        ("BOLT-1", "Main", 25000), ("NUT-1", "Main", 5063), ("OIL-1", "Bin", 310990)]
    assert [(o["rate_paise"], o["state"]) for o in plan.openings] == [
        (250, "create"), (125, "create"), (31099, "create")]
    assert [(p["location"], p["lines"]) for p in plan.postings] == [("Main", 2), ("Bin", 1)]
    assert plan.written() == {"products": 3, "facets": 3, "locations": 2, "openings": 3,
                              "postings": 2}


# ── b. A real run writes once, c. a second run writes nothing ─────────────


def test_r8_a_real_run_writes_once_and_a_second_run_writes_nothing(shop) -> None:
    w = shop
    first = _run_load(w, HEAD + BASE, dry=False)
    after = _counts(w)
    assert (after["product"], after["item_stock"], after["location"]) == (3, 3, 2)
    assert (after["stock_ledger"], after["stock_balance"], after["item_valuation"]) == (3, 3, 3)
    assert first.written() == {"products": 3, "facets": 3, "locations": 2, "openings": 3,
                               "postings": 2}
    entries = _ledger(w)
    assert {e["kind"] for e in entries} == {"opening"}
    assert sorted(e["value"]["minor"] for e in entries) == [5063, 25000, 310990]
    assert {e["source"].rsplit(":", 1)[1] for e in entries} == {"1"}
    assert all(e["source"].startswith("opening:") for e in entries)
    with w.p.admin_engine.connect() as c:
        valuation = {str(r[0]): r[1] for r in c.execute(text(
            "SELECT r.data->>'item_key', r.data->'stock_value'->>'minor' FROM studio_records r "
            "JOIN studio_objects o ON o.id = r.object_id "
            "WHERE o.package_id = CAST(:p AS uuid) AND o.name = 'item_valuation'"),
            {"p": w.pid}).all()}
    assert sorted(int(v) for v in valuation.values()) == [5063, 25000, 310990]

    second = _run_load(w, HEAD + BASE, dry=False)
    assert _counts(w) == after
    assert len(_ledger(w)) == 3
    assert second.written() == {"products": 0, "facets": 0, "locations": 0, "openings": 0,
                                "postings": 0}
    assert {x["state"] for x in second.products + second.facets + second.locations
            + second.openings} == {"exists"}
    # A dry run after the load finds all of it, and writes nothing.
    again = _run_load(w, HEAD + BASE, dry=True)
    assert again.written()["openings"] == 0 and _counts(w) == after


# ── d. A run that stopped half way ────────────────────────────────────────


def test_r8_a_run_that_stopped_half_way_is_completed_by_the_next(shop, monkeypatch) -> None:
    w = shop

    async def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("the box stopped")

    with monkeypatch.context() as stub:
        stub.setattr(loader, "_post", boom)
        with pytest.raises(RuntimeError):
            _run_load(w, HEAD + BASE, dry=False)
    half = _counts(w)
    assert (half["product"], half["item_stock"], half["location"]) == (3, 3, 2)
    assert half.get("stock_ledger", 0) == 0
    rest = _run_load(w, HEAD + BASE, dry=False)
    assert rest.written() == {"products": 0, "facets": 0, "locations": 0, "openings": 3,
                              "postings": 2}
    done = _counts(w)
    assert (done["stock_ledger"], done["stock_balance"], done["item_valuation"]) == (3, 3, 3)


def test_r8_a_file_that_grows_loads_only_the_new_rows(shop) -> None:
    w = shop
    lines = BASE.splitlines(keepends=True)
    _run_load(w, HEAD + "".join(lines[:2]), dry=False)
    mid = _counts(w)
    assert (mid["product"], mid["stock_ledger"]) == (2, 2)
    rest = _run_load(w, HEAD + BASE, dry=False)
    assert rest.written() == {"products": 1, "facets": 1, "locations": 1, "openings": 1,
                              "postings": 1}
    assert _counts(w)["stock_ledger"] == 3


# ── e. More than one posting holds ────────────────────────────────────────


def test_r8_a_location_over_the_write_cap_gets_several_postings(shop) -> None:
    w = shop
    n = loader.LINES_PER_POSTING + 4
    big = "".join(f"P-{i:03d},Part {i},7318,18,NOS,Main,{i + 1},{i + 1}.00\n" for i in range(n))
    plan = _run_load(w, HEAD + big, dry=True)
    assert [p["lines"] for p in plan.postings] == [loader.LINES_PER_POSTING, 4]
    assert loader.LINES_PER_POSTING * loader.WRITES_PER_LINE <= 50
    _run_load(w, HEAD + big, dry=False)
    entries = _ledger(w)
    assert len(entries) == n
    labels = sorted({e["source"] for e in entries})
    assert [s.rsplit(":", 1)[1] for s in labels] == ["1", "2"]
    assert len({e["posting_id"] for e in entries}) == 2
    done = _counts(w)
    again = _run_load(w, HEAD + big, dry=False)
    assert _counts(w) == done and again.written()["postings"] == 0


# ── f. The loader refuses a product id the catalog does not list ──────────


def test_r8_the_loader_refuses_a_product_id_the_catalog_does_not_list(shop) -> None:
    w = shop
    _run_load(w, HEAD + BASE, dry=False)

    async def probe(product_id: str) -> None:
        token = bind_tenant(w.a)
        try:
            async with tenant_session(w.a) as db:
                await loader.check_listed(db, ANA, product_id)
        finally:
            release_tenant(token)

    with pytest.raises(loader.LoadRefused) as refused:
        _run(w, lambda: probe(str(uuid.uuid4())))
    assert refused.value.code == "unknown_product"
    with w.p.admin_engine.connect() as c:
        listed = str(c.execute(text(
            "SELECT r.id FROM studio_records r JOIN studio_objects o ON o.id = r.object_id "
            "JOIN apps a ON a.id = o.package_id WHERE o.name = 'product' "
            "AND a.organization_id = CAST(:o AS uuid) LIMIT 1"), {"o": w.a}).scalar_one())
    _run(w, lambda: probe(listed))  # a listed product passes


def test_r8_each_item_of_the_load_names_a_listed_product(shop) -> None:
    w = shop
    _run_load(w, HEAD + BASE, dry=False)
    with w.p.admin_engine.connect() as c:
        items = {r[0] for r in c.execute(text(
            "SELECT r.data->'product'->>'id' FROM studio_records r "
            "JOIN studio_objects o ON o.id = r.object_id "
            "WHERE o.package_id = CAST(:p AS uuid) AND o.name = 'item_stock'"),
            {"p": w.pid}).all()}
        listed = {str(r[0]) for r in c.execute(text(
            "SELECT r.id FROM studio_records r JOIN studio_objects o ON o.id = r.object_id "
            "JOIN apps a ON a.id = o.package_id WHERE o.name = 'product' "
            "AND a.organization_id = CAST(:o AS uuid)"), {"o": w.a}).all()}
    assert len(items) == 3 and items <= listed


# ── g. The flags, and a refusal of the product path ───────────────────────


def test_r8_an_org_off_a_flag_is_refused_and_writes_nothing(shop, monkeypatch) -> None:
    w = shop
    before = _counts(w)
    monkeypatch.setattr(get_settings(), "ops_apps_orgs", w.b)
    with pytest.raises(loader.LoadRefused) as refused:
        _run_load(w, HEAD + BASE, dry=False)
    assert refused.value.code == "org_not_open"
    monkeypatch.setattr(get_settings(), "ops_apps_orgs", w.a)
    monkeypatch.setattr(get_settings(), "crm_products_orgs", w.b, raising=False)
    with pytest.raises(loader.LoadRefused) as refused:
        _run_load(w, HEAD + BASE, dry=True)
    assert refused.value.code == "org_not_open"
    assert _counts(w) == before


def test_r8_a_second_product_of_a_taken_sku_with_other_facts_refuses(shop) -> None:
    """The SKU exists with a name: the loader finds it by SKU and reuses it. A
    SKU that the file gives two sets of facts refuses at the parse."""
    w = shop
    _run_load(w, HEAD + BASE, dry=False)
    count = _counts(w)
    with pytest.raises(loader.LoadRefused) as refused:
        loader.parse(HEAD + BASE + "BOLT-1,Other name,7318,18,NOS,Bin,1,1\n")
    assert refused.value.code == "sku_conflict"
    assert _counts(w) == count


def test_r8_the_value_in_paise_is_exact(shop) -> None:
    w = shop
    _run_load(w, HEAD + "X-1,Gear,7318,18,NOS,Main,3.333,0.07\n", dry=False)
    (entry,) = _ledger(w)
    assert entry["value"]["minor"] == int((Decimal("3.333") * 7).to_integral_value(
        rounding="ROUND_HALF_UP"))
    assert entry["rate"] == {"minor": 7, "currency": "INR"}
