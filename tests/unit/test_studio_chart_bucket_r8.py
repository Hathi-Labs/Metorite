"""STU-LY-7c-2 — one group of a chart tile gives the same records as the list (R8).

Spec: ``project-docs/specs/studio_layouts.md`` §5 L4 and the LY-7 row of §8.
Code: ``workbench/control_plane/src/lib/studio/bucketFilter.ts`` turns one group of
an aggregate into list conditions. ``objects_store.aggregate_records`` and
``objects_store.query_records`` are the two reads.

The cases live in ``workbench/control_plane/src/lib/studio/__fixtures__/bucketCases.json``.
``bucketFilter.test.ts`` holds the TS module to each case. This suite runs each case
on a real database: for each group that the aggregate gives, the list read with the
tile filter, the dashboard period and the conditions of the group finds the same
count of records. Each field kind that a chart groups by has a case, and so do
the group with no value and the "No" group of a checkbox.

The store runs on a phase-4 promoted scratch database, as the app role with no
BYPASSRLS, so FORCE RLS binds each statement. Two organizations hold the same
object, and each reads only its own records.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_chart_bucket_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.

**The mutations (R7).**

* B1. ``bucketFilter.ts``: give a month the conditions of its first day only.
  ``bucketFilter.test.ts`` goes red, and when the fixture follows, this suite does.
* B2. ``objects_store._GROUP_KEY``: make the checkbox key ``"gk.v_bool"``. The
  "No" group then holds fewer records than ``eq false`` finds, and
  ``test_r8_each_group_of_each_kind_finds_the_same_records`` goes red.
* B3. ``objects_store._BUCKET_KEY``: drop `` AT TIME ZONE 'UTC'``. The datetime
  day groups move, and the same test goes red.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from gateway.studio import objects_store as store
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
_CASES = json.loads((_ROOT / "workbench/control_plane/src/lib/studio/__fixtures__/bucketCases.json")
                    .read_text(encoding="utf-8"))

TAG = uuid.uuid4().hex[:8]
ANA = f"ana.{TAG}@ly7c2.test"
_VIEWER = Viewer(ANA)

_PACKAGE_INSERT = (
    "INSERT INTO apps (slug, name, owner_email, workspace_path, organization_id, "
    "format, manifest) VALUES (:s, 'ly7c2', :oe, '', CAST(:org AS uuid), 'manifest', "
    "CAST(:manifest AS jsonb)) RETURNING id"
)
_PACKAGE_MANIFEST = json.dumps(
    {"studio": 1, "id": "ly7c2", "name": "ly7c2", "purpose": "The LY-7c-2 R8 suite."})

#: The records of org A. A key with no value is absent. Each date edge sits on
#: purpose: r2 and r3 fall on another UTC day or month than their local time.
_RECORDS: dict[str, dict[str, Any]] = {
    "r1": {"name": "Acme", "mail": "A@X.test", "stage": "new", "account": {"id": "acct-1"}, "qty": 3,
           "paid": True, "due": "2026-01-05", "at": "2026-01-05T23:30:00Z", "region": "north",
           "on": "2026-01-10", "stamp": "2026-01-10T10:00:00Z"},
    "r2": {"name": "acme", "mail": "b@x.test", "stage": "won", "account": {"id": "acct-2"}, "qty": 2.5,
           "paid": False, "due": "2026-01-05", "at": "2026-01-05T20:00:00-05:00", "region": "north",
           "on": "2026-02-01", "stamp": "2025-12-31T20:00:00Z"},
    "r3": {"name": "Acme", "stage": "won", "qty": 3, "due": "2026-02-10", "at": "2026-01-31T23:30:00-02:00",
           "region": "north", "on": "2026-03-31", "stamp": "2026-03-31T18:00:00Z"},
    "r4": {"mail": "a@x.test", "account": {"id": "acct-1"}, "qty": 0.25, "paid": True,
           "region": "north", "on": "2026-01-01", "stamp": "2026-03-31T19:00:00Z"},
    "r5": {"name": "Beta", "stage": "new", "qty": 3, "paid": False, "due": "2026-01-20",
           "at": "2026-01-20T12:00:00Z", "region": "south", "on": "2026-01-15", "stamp": "2026-02-01T00:00:00Z"},
    "r6": {"name": "Acme", "stage": "won", "paid": True, "due": "2026-02-28", "at": "2026-02-28T12:00:00Z",
           "region": "north", "on": "2026-04-01", "stamp": "2025-12-31T18:00:00Z"},
    "r7": {"name": "Acme", "region": "north", "on": "2026-03-01"},
    "r8": {},
}

#: Org B holds the same object with three of the records, so a count of org A that
#: takes a record of org B goes wrong.
_B_RECORDS = ("r1", "r2", "r5")


def _dsn(url: Any) -> str:
    return url.render_as_string(hide_password=False)


def _run(url: Any, fn: Callable[[], Any]) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(_dsn(url)):
            return await fn()
    return asyncio.run(go())


async def _define(org: str, pkg: str, name: str, fields: list[dict[str, Any]]) -> store.StudioObject:
    async with tenant_session(org) as db:
        made = await store.define_object(db, ANA, package_id=pkg, name=name, fields=fields)
    assert made is not None
    return made


async def _create(org: str, obj: store.StudioObject, rows: dict[str, dict[str, Any]]) -> None:
    async with tenant_session(org) as db:
        for data in rows.values():
            rec = await store.create_record(db, ANA, obj.id, data, package_id=obj.package_id, viewer=_VIEWER)
            assert rec is not None


def _spec(field: dict[str, Any]) -> dict[str, Any]:
    """The field spec of the store: the fixture field with no label."""
    return {k: v for k, v in field.items() if k != "label"}


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    p = promoted
    run = uuid.uuid4().hex[:6]
    pkgs: dict[str, str] = {}
    with p.admin_engine.begin() as c:
        for key, org in (("a", p.org_a), ("b", p.org_b)):
            pkgs[key] = str(c.execute(text(_PACKAGE_INSERT), {
                "s": f"ly7c2-{TAG}-{run}-{key}", "oe": ANA, "org": org,
                "manifest": _PACKAGE_MANIFEST}).scalar_one())
    fields = [_spec(f) for f in _CASES["fields"]]

    async def seed() -> SimpleNamespace:
        objs = {}
        for key, org, labels in (("a", p.org_a, tuple(_RECORDS)), ("b", p.org_b, _B_RECORDS)):
            await _define(org, pkgs[key], "account", [{"key": "name", "type": "text", "hot": True}])
            deal = await _define(org, pkgs[key], "deal", fields)
            await _create(org, deal, {k: _RECORDS[k] for k in labels})
            objs[key] = deal
        return SimpleNamespace(a=objs["a"], b=objs["b"])

    ns = _run(p.app_url, seed)
    ns.p, ns.org = p, {"a": p.org_a, "b": p.org_b}
    yield ns
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM studio_objects WHERE package_id IN (CAST(:a AS uuid), CAST(:b AS uuid))"),
                  {"a": pkgs["a"], "b": pkgs["b"]})
        c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": f"ly7c2-{TAG}-{run}-%"})


def _wire(value: Any) -> Any:
    """A group key as the door sends it (``invoke._wire``): a Decimal as exact text."""
    return format(value, "f") if isinstance(value, Decimal) else value


def _case(field: str, grain: str | None, key: Any) -> dict[str, Any] | None:
    for c in _CASES["cases"]:
        if c["field"] == field and c["grain"] == grain and c["key"] == key and type(c["key"]) is type(key):
            return c
    return None


async def _aggregate(org: str, obj: store.StudioObject, filter: list[Any], group_by: dict[str, Any]) -> Any:
    async with tenant_session(org) as db:
        return await store.aggregate_records(db, package_id=obj.package_id, object_id=obj.id, viewer=_VIEWER,
                                             filter=filter or None, group_by=group_by,
                                             measures=[{"op": "count"}])


async def _count(org: str, obj: store.StudioObject, filter: list[Any]) -> int:
    async with tenant_session(org) as db:
        page = await store.query_records(db, package_id=obj.package_id, object_id=obj.id, viewer=_VIEWER,
                                         filter=filter or None, limit=100)
    assert page is not None and page.total is not None
    return page.total


def _check(world: Any, org_key: str) -> list[tuple[str, int]]:
    """Each group of each group spec in each scenario, for one org. Answers the linked
    groups with their counts, so a caller can see that the run covered real groups."""
    obj = getattr(world, org_key)
    org = world.org[org_key]
    seen: list[tuple[str, int]] = []

    async def go() -> None:
        for sc in _CASES["scenarios"]:
            base = [*sc["tile"], *sc["period"]]
            for g in _CASES["groups"]:
                grain = g.get("bucket")
                field = next(f for f in _CASES["fields"] if f["key"] == g["field"])
                if field["type"] in ("date", "datetime") and grain is None:
                    grain = "day"
                agg = await _aggregate(org, obj, base, g)
                assert agg is not None and agg.other is None
                for group in agg.groups:
                    key = _wire(group.key)
                    case = _case(g["field"], grain, key)
                    assert case is not None, f"no fixture case for {g} key {key!r} in {sc['name']!r}"
                    if case["conditions"] is None:
                        continue  # the TS module gives this group no link
                    got = await _count(org, obj, [*base, *case["conditions"]])
                    assert got == group.count, (sc["name"], g, key, got, group.count)
                    seen.append((f"{g['field']}/{grain}/{key}", got))
    _run(world.p.app_url, go)
    return seen


def test_r8_each_group_of_each_kind_finds_the_same_records(world) -> None:
    seen = _check(world, "a")
    kinds = {s.split("/")[0] for s, _ in seen}
    assert kinds == {g["field"] for g in _CASES["groups"]}
    # The edges ran: the group with no value, the "No" group with a record that has
    # no value, and the UTC day of a datetime that is another local day.
    assert ("name/None/None", 1) in seen
    assert ("paid/None/False", 3) in seen
    assert ("at/day/2026-01-06", 1) in seen
    assert ("at/month/2026-02", 2) in seen


def test_r8_org_b_counts_its_own_records_only(world) -> None:
    seen = _check(world, "b")
    assert ("name/None/Acme", 1) in seen
    assert all(n <= len(_B_RECORDS) for _, n in seen)


def test_r8_a_number_key_is_plain_text_that_the_ts_module_links(world) -> None:
    """The door sends a number key as exact text with no exponent. The TS module links
    a key whose text goes to a JS number and back with no change, as each of these does."""
    async def go() -> Any:
        return await _aggregate(world.org["a"], world.a, [], {"field": "qty"})
    agg = _run(world.p.app_url, go)
    keys = {_wire(g.key) for g in agg.groups}
    assert keys == {"3", "2.5", "0.25", None}
    for k in keys - {None}:
        case = _case("qty", None, k)
        assert case is not None and case["conditions"] == [{"field": "qty", "op": "eq", "value": float(k) if "." in k else int(k)}]
