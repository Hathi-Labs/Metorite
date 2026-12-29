"""BRAIN-12a (task 6846): a merge of two CRM records takes the links of the Studio
apps with it, and its Undo gives them back, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-12.md``. The CRM half is
``test_crm_merge_r8.py``. The databases come from ``scripts/dev_db.sh --export``.
Without them each test here SKIPS, and a skip is not a pass.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from gateway.studio import objects_store, packages_store
from gateway.studio.objects_store import Write
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_merge_r8 import _compare, _merge, _undo, ms  # noqa: F401
from tests.unit.test_crm_product_r8 import _app_dsn
from tests.unit.test_crm_recycle_r8 import _make, _run, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_draft_live_r8 import go_live

pytestmark = _DB_GATE

ANA = "ana@brain12.test"
_VIEWER = Viewer(ANA)
TABLE = {"leads": "crm_leads", "contacts": "crm_contacts", "organizations": "crm_companies"}
TARGET = {"leads": "crm.lead", "contacts": "crm.contact", "organizations": "crm.company"}
FIELD = {"leads": "lead", "contacts": "person", "organizations": "customer"}


def _objects() -> list[dict[str, Any]]:
    fields = [
        {"key": "title", "type": "text"},
        {"key": "customer", "type": "relation", "to": "crm.company", "hot": True},
        {"key": "payer", "type": "relation", "to": "crm.account"},
        {"key": "person", "type": "relation", "to": "crm.contact"},
        {"key": "lead", "type": "relation", "to": "crm.lead"},
        {"key": "parties", "type": "relation", "to": "crm.company", "many": True},
    ]
    return [{"name": "claim", "fields": fields},
            {"name": "ledger", "append_only": True, "fields": fields}]


async def _app(p: Any, org: str, name: str) -> SimpleNamespace:
    """A live app of Ana with ``claim`` and the append-only ``ledger``."""
    manifest = {"studio": 1, "id": name, "name": "Claims", "purpose": "Track the claims.",
                "objects": _objects()}
    async with tenant_engine_scope(_app_dsn(p)), tenant_session(org) as db:
        made = await packages_store.create_package(db, ANA, manifest,
                                                   author=packages_store.NO_HISTORY)
        await go_live(db, ANA, made.id)
        await objects_store.sync_objects(db, ANA, package_id=made.id, objects=manifest["objects"])
        ids = {o.name: o.id for o in await objects_store.list_objects(db, made.id)}
    return SimpleNamespace(p=p, org=org, pkg=made.id, **ids)


async def _put(app: Any, obj: str = "claim", **data: Any) -> str:
    async with tenant_engine_scope(_app_dsn(app.p)), tenant_session(app.org) as db:
        [rec] = await objects_store.apply_writes(
            db, ANA, package_id=app.pkg, viewer=_VIEWER,
            writes=[Write("create", getattr(app, obj), data={"title": "C", **data})])
    return rec.id


def _data(p: Any, record: str) -> dict[str, Any]:
    [[data]] = _run(p, "SELECT data FROM studio_records WHERE id = CAST(:r AS uuid)", r=record)
    return dict(data)


def _one(ident: str) -> dict[str, str]:
    return {"id": ident}


@pytest.fixture
def apps(ms, app_engine, monkeypatch):  # noqa: F811
    """The CRM of two orgs with the merge on, and Studio on. The apps go at the end."""
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "crm_merge_app_links_orgs", "*", raising=False)
    yield ms
    with ms.admin_engine.begin() as c:
        ids = [str(i) for i, in c.execute(text("SELECT id FROM apps WHERE slug LIKE 'brain12-%'"))]
        for table, col in (("app_audit", "app_id"), ("studio_objects", "package_id"),
                           ("app_versions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE slug LIKE 'brain12-%'"))


def _name() -> str:
    return f"brain12-{uuid.uuid4().hex[:8]}"


@pytest.mark.parametrize("slug", ["leads", "contacts", "organizations"])
async def test_r8_a_merge_takes_each_link_with_it(apps, slug) -> None:
    """The fault of task 6846: before BRAIN-12a the second claim named a record that is gone."""
    o = apps.org_a
    app, key = await _app(apps, o, _name()), FIELD[slug]
    kept, gone = _make(apps, o, TABLE[slug]), _make(apps, o, TABLE[slug])
    first, second = await _put(app, **{key: _one(kept)}), await _put(app, **{key: _one(gone)})
    await _merge(apps, o, slug, kept, gone)
    assert _data(apps, first)[key] == _one(kept)
    assert _data(apps, second)[key] == _one(kept)
