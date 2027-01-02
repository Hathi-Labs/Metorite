"""R7 fence — Mirror mode makes a provider's records read-only (WS-53 CRM-Z6).

Spec: ``project-docs/specs/crm_platform.md`` §3.2, §3.3, §3.5 rule 2, §13 CRM-Z6.

Against a REAL Postgres, through the real ``/crm`` router, as the NON-privileged
role (no superuser, no BYPASSRLS):

- in Mirror mode, each write to a row with ``ext_source`` set is 409
  ``mirrored_record`` (edit, status move, delete), for all four entities;
- a create of a lead, deal, contact or company is 409 ``mirror_mode_create``;
- a Metorite-only activity (``ext_source`` NULL) saves, and so does an edit and a
  delete of it, even when it hangs on a mirrored record;
- a write to the stages or the lost reasons is 409 ``mirror_mode_settings``;
- in Native mode, and with no mode, the same writes work as before;
- a static check: each write route in ``routes/crm/`` reaches the guard.

The static checks run with no database. The rest need ``_DB_GATE``.
"""

from __future__ import annotations

import ast
import re
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_CRM = Path(__file__).resolve().parents[2] / "apps/services/gateway/gateway/routes/crm"

ENTITIES = {
    "leads": "crm_leads", "deals": "crm_deals",
    "contacts": "crm_contacts", "organizations": "crm_companies",
}
_CREATE = {
    "leads": {"first_name": "Ravi", "last_name": "Rao"},
    "deals": {"name": "New deal"},
    "contacts": {"first_name": "Priya"},
    "organizations": {"name": "Acme"},
}
_EDIT = {
    "leads": {"first_name": "X"}, "deals": {"name": "X"},
    "contacts": {"first_name": "X"}, "organizations": {"name": "X"},
}
_TABLES = (
    "crm_status_changes", "crm_activities", "crm_deals", "crm_leads",
    "crm_contacts", "crm_companies", "crm_deal_statuses", "crm_lead_statuses",
    "crm_lost_reasons", "crm_settings",
    # CRM-Q6a: the generic record store. No native writer exists.
    "crm_module_records",
)


# ── The static fence (no database) ──────────────────────────────────────────

#: A route reaches the guard when it, or a same-module helper it calls, makes
#: one of these calls. ``insert_row`` and ``update_row`` call the guard inside.
_GUARD_NAMES = {"assert_writable", "insert_row", "update_row"}

#: A guard that counts in ONE module only. ``forms.py`` writes ``crm_forms``,
#: which is in no Mirror table set, so each write refuses Mirror mode up front
#: (task 4936). ``test_crm_forms_r8.py`` proves the 409 for each write.
#: CRM-M10-UX-4 (task 5014): the test submit imports ``_refuse_mirror`` of
#: ``forms.py`` and calls it before it reads the form.
#: WF-4 LP-3 (task 5900): the picture of a page does the same.
#: WF-2d (task 5897): so does the module from a form, before it reads the form.
#: ``test_crm_module_from_form_r8.py`` proves the 409.
_MODULE_GUARDS = {"forms.py": {"_refuse_mirror"}, "form_test.py": {"_refuse_mirror"},
                  "form_pictures.py": {"_refuse_mirror"}, "form_new_module.py": {"_refuse_mirror"},
                  # UX-1b2 (task 5568): the try of a failed answer, proven in
                  # ``test_crm_form_again_r8.py``.
                  "form_again.py": {"_refuse_mirror"},
                  # WF-3c (task 6092): the draft of a live form, the same way.
                  "form_versions.py": {"_refuse_mirror"},
                  # OI-6b-5a (task 7496): the picture of a product calls ``assert_writable``
                  # through ``_writable``, proven in ``test_crm_product_r8.py``.
                  "product_pictures.py": {"_writable"},
                  # CRX 6b (task 6131): a merge and its Undo, proven in
                  # ``test_crm_merge_r8.py``.
                  "merge.py": {"_gate"},
                  # CRX 10b (task 6195): the save of the lead rules, proven in
                  # ``test_crm_assign_r8.py``.
                  "assign.py": {"refuse_in_mirror_mode"}}

#: Write routes that may skip the guard, each with the reason.
#: ⚠️ The legacy Zoho sync must be OFF in Mirror mode, and CRM-Z5 replaces it.
#: The legacy import and the stage repair refuse Mirror mode up front.
_EXEMPT = {
    # The legacy Zoho importer and sync trigger. The sync engine (CRM-Z5)
    # replaces them, and `upsert_from_source` is the mirror's own bypass.
    "import_zoho.py", "sync_zoho.py",
    # Writes the organization's own mode. It is not a CRM record write.
    "settings.py",
    # CRM-Z2: writes the connection registry and sets the mode to Mirror. It
    # is not a CRM record write.
    "connection.py",
    # CRM-Z5: starts a sync run. Its records go through upsert_from_source,
    # the one bypass, and never through a route.
    "sync.py",
    # Re-run AI analysis: starts the mapping, labels and questions steps that
    # end a sync run. It writes no record table, and works in Mirror mode only.
    "analysis.py",
    # CRM-FORMS WF-1a (task 5891): the preview of a form. It is a POST because
    # a form does not fit in a URL. It is a read, and it writes nothing.
    "form_preview.py",
    # CRX 10c (task 6190): the points of a lead. A save writes one row of
    # `org_settings` and no record table, so it works in Mirror mode too.
    "lead_points.py",
    # CRM-Q8: saved views. A view is a member's saved list, not a CRM record, so
    # it works in Mirror mode. It writes `crm_views` and no record table.
    "views.py",
    # CRM-Q7a: the Field map. It writes `crm_field_rules` and no record table,
    # and it works in Mirror mode only. The sync applies a rule through the
    # field-rule door, which the raw-write fence below allows by name.
    "field_rules.py",
    # CRM-Q18-1: the versions of the Field map. It writes `crm_mapping_plans`
    # and `crm_field_rules` and no record table, and it works in Mirror mode
    # only. The sync applies a rule through the field-rule door.
    "mapping_plans.py",
    # CRM-Q20-2: the suggestions of the mapping. An approve, an Undo and a
    # dismiss write `crm_mapping_plans` through `mapping_plans.commit` and the
    # cursor row `zoho:map_dismissed`, and no record table. They work in
    # Mirror mode only. `test_every_raw_write_to_a_guarded_table_is_guarded`
    # does not read this list, so a raw write to a record table there fails.
    "suggestions.py",
    # CRM-Q32-2: the corrections of the catalogue and the answers of the open
    # questions. They write `crm_mapping_plans` through `apply_catalogue`,
    # `write_draft` and `commit`, and the cursor row `zoho:questions`, and no
    # record table. They work in Mirror mode only. The raw-write fence below
    # does not read this list either.
    "catalogue.py", "questions.py",
    # SEM-8: the verified questions. A save and a repair write `crm_mapping_plans`
    # through `mapping_plans.commit` and `write_draft`, and no record table.
    # The match route is a READ that uses POST. They work in Mirror mode only.
    "verified_queries.py",
    # CRM-Q33: the business rules. They write `crm_business_rules`, a member's
    # or the org's own words, and no record table. They work in Mirror mode
    # only. The raw-write fence below does not read this list either.
    "rules.py",
    # CRM-Z10b: the switch to Native. Phase 1 starts a sync run. Phase 2
    # writes the mode, the names, the watermark, and the two raw writes that
    # the fence below allows by name. It writes no record table. The guard
    # would refuse it, because the mode is `mirror` until phase 2 commits.
    "cutover.py",
    # WS-CRM CRM-M1: the Change history. It writes `crm_change_log` and no
    # record table. Its Undo calls the write helper of the route of each
    # change (`admin.patch_status_in` and the rest), and that helper keeps
    # the guard of its route. The registry of the Undo functions hides
    # those calls from this scan, so `test_crm_change_history.py` holds them.
    "change_log.py",
    # CRX 2b (task 6056): the value groups. They write `crm_value_groups` and
    # `crm_value_group_members` and no record table, so they work in Mirror
    # mode too: a group changes no value of Zoho.
    "value_groups.py",
    # CRX 6a (task 2735): the import. It writes its own two tables, and records
    # through `insert_row` and `update_row`, which hold the guard. The upload,
    # the start, each batch and the Undo refuse a Mirror CRM too, and
    # `test_crm_imports_r8.py` proves it.
    "imports.py",
    # CRX 6c (task 6130): the bulk edit. It writes the runs of the import, and
    # records through `records.patch_record`, which holds the guard. The count,
    # the start, each batch and the Undo refuse a Mirror CRM too, and
    # `test_crm_bulk_edit_r8.py` proves it.
    "bulk_edit.py",
    # CRX 6e (task 6132): the tags. They write `crm_tags` and `crm_record_tags` and
    # no record table, and each write route refuses Mirror mode by itself.
    "tags.py",
    # CRX 6d (task 6114): the Recycle bin. The delete for good, and the daily
    # clean-up, write `crm_deleted_records` and `crm_merged_ids` only, in each mode:
    # they erase personal data. The restore calls `refuse_in_mirror_mode` and `assert_writable` first,
    # and `test_crm_recycle_r8.py` proves it.
    "recycle.py",
    # CRM-M10-UX-7b (task 5017, owner answer D1): the delete of one form
    # submission. It deletes `crm_form_submissions`, `crm_consents` and
    # `crm_form_mails` only, which no sync reads or writes, and no record. It
    # erases personal data, so it works in each mode, the same as the Recycle
    # bin. `test_crm_forms_erasure_r8.py` proves the delete in Mirror mode.
    "form_erase.py",
    # CRX 9c (task 6151): the targets. They write `crm_targets` and no record
    # table. The read and the write refuse a Mirror CRM with 409
    # `mirror_mode_targets`, and `test_crm_targets_r8.py` proves it.
    "targets.py",
    # CRX 10g-1 (task 7089): the quotes. Each write route calls the guard first
    # (409 `mirror_mode_quote`). `forget` has no guard: it erases the quotes of a
    # deal that goes for good, in each mode. `test_crm_quotes_r8.py` proves both.
    "quotes.py",
    # CRX 10k-1 (task 7581): the price lists. They write Studio records and no record table.
    # Each write calls the same guard first. `test_crm_price_lists_r8.py` proves it.
    "price_lists.py",
    # CRX 10j-4 (task 7564): the quote templates. They write `crm_quote_templates` and no
    # record table. The create and the change call the same guard first. The
    # delete has none: a template can hold the name of a person, and an admin must be able to
    # remove it in each mode. `test_crm_quote_templates_r8.py` proves both.
    "quote_templates.py",
}


def _calls(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            f = sub.func
            names.add(f.id if isinstance(f, ast.Name) else getattr(f, "attr", ""))
    return names


def _reach(start: ast.AST, funcs: dict[str, ast.AST]) -> set[str]:
    """Every call name reachable from *start* through same-module helpers."""
    seen: set[str] = set()
    todo = [start]
    while todo:
        for name in _calls(todo.pop()):
            if name not in seen:
                seen.add(name)
                if name in funcs:
                    todo.append(funcs[name])
    return seen



def test_core_insert_and_update_call_the_guard() -> None:
    tree = ast.parse((_CRM / "core.py").read_text(encoding="utf-8"))
    for name in ("insert_row", "update_row"):
        fn = next(n for n in ast.walk(tree)
                  if isinstance(n, ast.AsyncFunctionDef) and n.name == name)
        assert "assert_writable" in _calls(fn), name



def test_the_mirror_upsert_does_not_call_the_guard() -> None:
    tree = ast.parse((_CRM / "core.py").read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree)
              if isinstance(n, ast.AsyncFunctionDef) and n.name == "upsert_from_source")
    assert "assert_writable" not in _calls(fn)


# ── CRM-Z10b: the guard holds the mode FOR SHARE ────────────────────────────


class _ModeRecorder:
    """A session that answers each read with one ``crm_settings`` row."""

    def __init__(self, mode: str) -> None:
        self.mode = mode
        self.statements: list[str] = []

    async def execute(self, statement: Any, params: Any = None) -> Any:
        self.statements.append(" ".join(str(statement).split()))
        row = type("Row", (), {"mode": self.mode})()
        return type("Result", (), {"first": lambda _self: row})()


_ORG = "0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de0001"


async def test_the_mode_read_takes_a_share_lock_only_when_asked() -> None:
    from gateway.routes.crm import core

    db = _ModeRecorder("mirror")
    assert await core.is_mirror_mode(db, _ORG) is True
    assert await core.is_mirror_mode(db, _ORG, lock=True) is True
    assert await core.is_mirror_mode(db, None, lock=True) is True
    assert not db.statements[0].endswith("FOR SHARE")
    assert db.statements[1].endswith("FOR SHARE")
    assert db.statements[2] == "SELECT mode FROM crm_settings FOR SHARE"


async def test_the_write_guard_and_the_overlay_check_hold_the_mode() -> None:
    """An overlay edit that read ``mirror`` holds the row until it commits, so
    the switch to Native folds that edit and never runs beside it. The R8
    race is ``test_crm_cutover_switch_r8.py`` item 18."""
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.crm import admin, core

    db = _ModeRecorder("mirror")
    await core.assert_writable(db, _ORG, "crm_deal_statuses", {"ui_color": "red"})
    assert db.statements and db.statements[-1].endswith("FOR SHARE")
    db.statements.clear()
    token = bind_tenant(_ORG)
    try:
        assert await admin._check_mode(db, "crm_deal_statuses", {"ui_color": "red"})
    finally:
        release_tenant(token)
    assert db.statements[0].endswith("FOR SHARE")
    # The order route picks its column from a mode it holds.
    tree = ast.parse((_CRM / "admin.py").read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree)
              if isinstance(n, ast.AsyncFunctionDef) and n.name == "order_statuses")
    reads = [
        c for c in ast.walk(fn)
        if isinstance(c, ast.Call) and getattr(c.func, "id", "") == "is_mirror_mode"
    ]
    assert reads and all(
        any(k.arg == "lock" and getattr(k.value, "value", None) is True for k in c.keywords)
        for c in reads
    )


# ── The database tests ──────────────────────────────────────────────────────

def _principal(email: str, org: str, *perms: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email=email, role=UserRole.EMPLOYEE, access=build_access(list(perms)),
        organization_id=org,
    )


def _admin(org: str) -> Any:
    return _principal("admin@crm-z6.test", org, "feature:crm", "admin:access:manage")


async def _call(p: Any, user: Any, method: str, path: str, body: dict | None = None) -> Any:
    """One request through the real ``/crm`` router. The tenant comes from the user."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes import crm as crm_package

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(crm_package.router)
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        dsn = p.app_url.render_as_string(hide_password=False)
        async with (
            tenant_engine_scope(dsn),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://crm.test",
            ) as client,
        ):
            return await client.request(method, path, json=body)
    finally:
        release_tenant(scope)


def _purge(p: Any) -> None:
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
            for table in _TABLES:
                c.execute(text(
                    f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                    {"o": org})


@pytest.fixture
def ns(promoted, monkeypatch):  # noqa: F811 — a fixture
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    _purge(promoted)
    yield promoted
    _purge(promoted)


def _set_mode(p: Any, mode: str | None) -> None:
    if mode is None:
        return
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO crm_settings (organization_id, mode) "
            "VALUES (CAST(:o AS uuid), :m) ON CONFLICT (organization_id) "
            "DO UPDATE SET mode = EXCLUDED.mode"), {"o": p.org_a, "m": mode})


def _seed(p: Any, *, mirrored: bool) -> dict[str, str]:
    """Stages, then one row per entity. Returns the ids by slug."""
    src = "zoho" if mirrored else None
    ids: dict[str, str] = {}
    with p.admin_engine.begin() as c:
        def one(sql: str, **kw: Any) -> str:
            return str(c.execute(text(sql), {"o": p.org_a, **kw}).scalar())

        def ext(tag: str) -> dict[str, Any]:
            return {"s": src, "x": f"{tag}-{uuid.uuid4().hex[:6]}" if src else None}

        for key, table, name, kind, pos in (
            ("deal_status", "crm_deal_statuses", "Open", "open", 0),
            ("deal_status2", "crm_deal_statuses", "Next", "ongoing", 1),
            ("lead_status", "crm_lead_statuses", "New", "open", 0),
            ("lead_status2", "crm_lead_statuses", "Working", "ongoing", 1),
        ):
            ids[key] = one(
                f"INSERT INTO {table} (organization_id, name, type, position) "
                "VALUES (CAST(:o AS uuid), :n, :t, :p) RETURNING id",
                n=name, t=kind, p=pos)
        ids["lost"] = one(
            "INSERT INTO crm_lost_reasons (organization_id, label, position) "
            "VALUES (CAST(:o AS uuid), 'Price', 0) RETURNING id")
        ids["organizations"] = one(
            "INSERT INTO crm_companies (organization_id, name, ext_source, ext_id) "
            "VALUES (CAST(:o AS uuid), 'Acme', :s, :x) RETURNING id", **ext("c"))
        ids["contacts"] = one(
            "INSERT INTO crm_contacts (organization_id, first_name, ext_source, ext_id) "
            "VALUES (CAST(:o AS uuid), 'Priya', :s, :x) RETURNING id", **ext("p"))
        ids["leads"] = one(
            "INSERT INTO crm_leads (organization_id, lead_name, status_id, "
            "ext_source, ext_id) VALUES (CAST(:o AS uuid), 'Ravi', "
            "CAST(:st AS uuid), :s, :x) RETURNING id",
            st=ids["lead_status"], **ext("l"))
        ids["deals"] = one(
            "INSERT INTO crm_deals (organization_id, name, status_id, "
            "ext_source, ext_id) VALUES (CAST(:o AS uuid), 'Big', "
            "CAST(:st AS uuid), :s, :x) RETURNING id",
            st=ids["deal_status"], **ext("d"))
    return ids


async def _run(ns: Any, calls: list[tuple[str, str, dict | None]]) -> list[Any]:
    return [await _call(ns, _admin(ns.org_a), m, p, b) for m, p, b in calls]


@_DB_GATE
@pytest.mark.parametrize("slug", list(ENTITIES))
async def test_mirror_refuses_edit_move_and_delete_of_a_mirrored_row(
    ns, app_engine, slug,  # noqa: F811
) -> None:
    _set_mode(ns, "mirror")
    ids = _seed(ns, mirrored=True)
    rid = ids[slug]
    calls: list[tuple[str, str, dict | None]] = [
        ("PATCH", f"/crm/{slug}/{rid}", _EDIT[slug]),
        ("DELETE", f"/crm/{slug}/{rid}", None),
    ]
    if slug in ("leads", "deals"):
        move = ids["lead_status2"] if slug == "leads" else ids["deal_status2"]
        calls.append(("PATCH", f"/crm/{slug}/{rid}", {"status_id": move}))
    if slug == "leads":
        calls.append(("POST", f"/crm/leads/{rid}/convert", {}))
    if slug == "deals":
        calls.append(("POST", f"/crm/deals/{rid}/contacts",
                      {"contact_id": ids["contacts"]}))
    for r in await _run(ns, calls):
        assert r.status_code == 409, r.text
        detail = r.json()["detail"]
        assert detail["code"] == "mirrored_record"
        assert detail["source"] == "zoho"
        assert "Zoho" in detail["message"]
    with ns.admin_engine.connect() as c:  # nothing moved
        n = c.execute(text(
            f"SELECT count(*) FROM {ENTITIES[slug]} WHERE id = CAST(:i AS uuid)"),
            {"i": rid}).scalar()
        moves = c.execute(text("SELECT count(*) FROM crm_status_changes")).scalar()
    assert n == 1 and moves == 0


@_DB_GATE
@pytest.mark.parametrize("slug", list(ENTITIES))
async def test_mirror_refuses_a_create(ns, app_engine, slug) -> None:  # noqa: F811
    _set_mode(ns, "mirror")
    _seed(ns, mirrored=True)
    r = await _call(ns, _admin(ns.org_a), "POST", f"/crm/{slug}", _CREATE[slug])
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "mirror_mode_create"


@_DB_GATE
async def test_a_metorite_only_note_saves_on_a_mirrored_record(ns, app_engine) -> None:  # noqa: F811
    _set_mode(ns, "mirror")
    ids = _seed(ns, mirrored=True)
    admin = _admin(ns.org_a)
    for slug in ENTITIES:
        r = await _call(ns, admin, "POST", f"/crm/{slug}/{ids[slug]}/activities",
                        {"type": "note", "subject": "n", "body": "mine"})
        assert r.status_code == 201, r.text
        aid = r.json()["id"]
        edit = await _call(ns, admin, "PATCH", f"/crm/activities/{aid}", {"body": "b"})
        assert edit.status_code == 200, edit.text
        gone = await _call(ns, admin, "DELETE", f"/crm/activities/{aid}")
        assert gone.status_code == 200, gone.text


@_DB_GATE
async def test_a_mirrored_activity_is_read_only(ns, app_engine) -> None:  # noqa: F811
    _set_mode(ns, "mirror")
    ids = _seed(ns, mirrored=True)
    with ns.admin_engine.begin() as c:
        aid = str(c.execute(text(
            "INSERT INTO crm_activities (organization_id, type, subject, deal_id, created_by, "
            "ext_source, ext_id) VALUES (CAST(:o AS uuid), 'note', 's', "
            "CAST(:d AS uuid), 'sync', 'zoho', 'a-1') RETURNING id"),
            {"o": ns.org_a, "d": ids["deals"]}).scalar())
    admin = _admin(ns.org_a)
    for method, body in (("PATCH", {"body": "x"}), ("DELETE", None)):
        r = await _call(ns, admin, method, f"/crm/activities/{aid}", body)
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["code"] == "mirrored_record"


@_DB_GATE
async def test_mirror_refuses_pipeline_settings(ns, app_engine) -> None:  # noqa: F811
    _set_mode(ns, "mirror")
    ids = _seed(ns, mirrored=True)
    calls: list[tuple[str, str, dict | None]] = [
        ("POST", "/crm/statuses/deal", {"name": "Z", "type": "open"}),
        ("PATCH", f"/crm/statuses/deal/{ids['deal_status']}", {"name": "Z"}),
        ("DELETE", f"/crm/statuses/deal/{ids['deal_status2']}", None),
        ("POST", "/crm/lost-reasons", {"label": "Z"}),
        ("PATCH", f"/crm/lost-reasons/{ids['lost']}", {"label": "Z"}),
        ("DELETE", f"/crm/lost-reasons/{ids['lost']}", None),
    ]
    for r in await _run(ns, calls):
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["code"] == "mirror_mode_settings"


@_DB_GATE
@pytest.mark.parametrize("mode", ["native", None])
async def test_native_mode_and_no_mode_are_unchanged(ns, app_engine, mode) -> None:  # noqa: F811
    _set_mode(ns, mode)
    ids = _seed(ns, mirrored=False)
    admin = _admin(ns.org_a)
    for slug in ENTITIES:
        r = await _call(ns, admin, "PATCH", f"/crm/{slug}/{ids[slug]}", _EDIT[slug])
        assert r.status_code == 200, r.text
        assert r.json()["ext_source"] is None and r.json()["custom"] == {}
    made = await _call(ns, admin, "POST", "/crm/contacts", _CREATE["contacts"])
    assert made.status_code == 201, made.text
    assert (await _call(ns, admin, "POST", "/crm/lost-reasons",
                        {"label": "Z"})).status_code == 201
    # A row that looks mirrored is editable outside Mirror mode.
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE crm_contacts SET ext_source='zoho', ext_id='k' "
            "WHERE id = CAST(:i AS uuid)"), {"i": ids["contacts"]})
    r = await _call(ns, admin, "PATCH", f"/crm/contacts/{ids['contacts']}",
                    {"first_name": "Y"})
    assert r.status_code == 200, r.text
    assert (await _call(ns, admin, "DELETE",
                        f"/crm/contacts/{ids['contacts']}")).status_code == 200


@_DB_GATE
async def test_the_wire_carries_the_mirror_fields(ns, app_engine) -> None:  # noqa: F811
    _set_mode(ns, "mirror")
    ids = _seed(ns, mirrored=True)
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE crm_deals SET ext_modified_at = now(), "
            "custom = CAST(:j AS jsonb) WHERE id = CAST(:i AS uuid)"),
            {"i": ids["deals"], "j": '{"k": 1}'})
    admin = _admin(ns.org_a)
    for slug in ENTITIES:
        one = await _call(ns, admin, "GET", f"/crm/{slug}/{ids[slug]}")
        assert one.status_code == 200, one.text
        assert one.json()["ext_source"] == "zoho"
        listed = (await _call(ns, admin, "GET", f"/crm/{slug}")).json()
        assert listed["rows"][0]["ext_source"] == "zoho"
    deal = (await _call(ns, admin, "GET", f"/crm/deals/{ids['deals']}")).json()
    assert deal["custom"] == {"k": 1}
    assert deal["ext_modified_at"] and deal["ext_id"]


# ── Raw SQL writes (review P2-a) ────────────────────────────────────────────

_RAW_WRITE = re.compile(
    r"(UPDATE|INSERT\s+INTO|DELETE\s+FROM)\s+(\{[a-z_.]+\}|crm_(leads|deals|contacts|"
    r"companies|activities|deal_statuses|lead_statuses|lost_reasons|pipelines|"
    r"pipeline_stages|module_records|"
    # CRM-C4a: the two tables of the field studio. Zoho owns the fields in
    # Mirror mode until CRM-C5 (crm_platform.md §20.7 item 10).
    r"field_defs|field_sections|"
    # CRM-C6a: the lead-conversion mapping. Zoho owns it in Mirror mode
    # (crm_platform.md §20.9).
    r"convert_mappings))",
    re.IGNORECASE,
)
#: Functions that write raw SQL to a guarded table and are not guarded. Each has
#: a reason. A bookkeeping write on a row that a guarded function already loaded
#: is fine. A new entry needs a reason a reviewer accepts.
_RAW_ALLOW = {
    # CRX 6d: the writes of a restore. Only `recycle.restore_in` calls them, and it
    # runs `refuse_in_mirror_mode` and `assert_writable` before any of them.
    "recycle.py::_put_record", "recycle.py::_put_timeline", "recycle.py::_put_links",
    # CRX 6b: the rows that a merge and its Undo move. Only `merge._merge` and
    # `merge._undo_merge` call them, after `refuse_in_mirror_mode`.
    "merge.py::_move", "merge.py::_move_back",
    # Bump `last_activity_at` after a guarded activity write.
    "core.py::bump_last_activity",
    # The mirror's own bypass and the legacy upsert helpers (not routes).
    "core.py::upsert_by_zoho_id", "core.py::upsert_from_source",
    # CRM-Z5: the delete half of the same bypass. Only `crm_sync/` calls it,
    # and `test_crm_upsert_from_source_fence.py` keeps routes, agents and
    # skills from naming it.
    "core.py::delete_from_source",
    # CRM-Q2: the stages of a mirrored pipeline. The third door of the same
    # bypass, fenced by name in `test_crm_upsert_from_source_fence.py`.
    "core.py::set_pipeline_stages_from_source",
    # CRM-Q6a: the two doors of the generic record store. Only `crm_sync/`
    # calls them, and the same name fence keeps routes, agents and skills out.
    # `crm_module_records` has no native writer, so any other raw write to it
    # from a route fails here.
    "core.py::upsert_module_records_from_source",
    "core.py::delete_module_records_from_source",
    # Task 3870: the seen stamp of the same store. It sets `ext_seen_at` only,
    # names the org, and only the delete walk of `crm_sync/` calls it. The
    # same name fence keeps routes, agents and skills out.
    "core.py::mark_module_records_seen_from_source",
    # CRM-C3: the merge of two stage rows after a Zoho rename. The seventh
    # door. Only files under `crm_sync/` may name it, by the same name fence.
    "core.py::merge_status_from_source",
    # CRM-Q7a: the field-rule door. It fills only a NULL column of a mirrored
    # row, or clears a free column, and only `crm_sync/` names it
    # (`test_crm_upsert_from_source_fence.py`).
    "core.py::apply_field_rule_from_source",
    # CRM-U14: the stage-time repair. It sets only `status_changed_at` of a
    # Zoho deal from the stored Zoho value, and only `crm_sync/` names it
    # (`test_crm_upsert_from_source_fence.py`).
    "core.py::restamp_deal_stage_from_source",
    "core.py::insert_row", "core.py::update_row",
    # The legacy importer, the sync and the stage repair refuse Mirror mode.
    "import_zoho.py", "sync_zoho.py",
    # The seed runs when the mode becomes Native only.
    "seed.py",
    # CRM-U5b: Change CRM setup. Deletes the org's stages and lost reasons
    # only after the route proved 0 records and no connected Zoho.
    "settings.py::_reset_setup",
    # CRM-X0: the start over. It removes mirrored rows on purpose, after the
    # admin check, the typed DELETE and the stop of the sync. Only
    # `settings.py` may call it (`test_crm_upsert_from_source_fence.py`).
    "core.py::reset_crm_from_admin",
    # CRM-C4a: the two writes of one place in the layout. Only `put_layout`
    # calls them, after its own `assert_writable`, in the same session.
    "field_studio.py::write_section_position",
    "field_studio.py::write_field_position",
    # CRM-Z10b: the switch to Native. Phase 2 folds the overlay into the two
    # status tables and makes each field a Metorite field, in ONE transaction,
    # after it holds `crm_settings` FOR UPDATE and checks the mode is still
    # `mirror`. The guard would refuse both, because the mode IS `mirror`
    # until the same transaction ends. Only `cutover.py` names the two
    # (`test_crm_upsert_from_source_fence.py`).
    "cutover.py::fold_cutover_overlay",
    "cutover.py::own_cutover_fields",
}
_REFUSES = {"assert_writable", "refuse_in_mirror_mode"}


def _unguarded_raw_writes(source: str, name: str) -> list[str]:
    tree = ast.parse(source)
    bad = []
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        # Only a function's own strings: a nested def is checked on its own.
        body = ast.Module(body=fn.body, type_ignores=[])
        text_ = " ".join(
            ast.unparse(c) for c in ast.walk(body)
            if isinstance(c, ast.JoinedStr)
            or (isinstance(c, ast.Constant) and isinstance(c.value, str))
        )
        if _RAW_WRITE.search(text_) and not (_calls(fn) & _REFUSES):
            key = f"{name}::{fn.name}"
            if key not in _RAW_ALLOW and name not in _RAW_ALLOW:
                bad.append(key)
    return bad



def test_the_raw_write_fence_catches_a_planted_update() -> None:
    nl = chr(10)
    planted = (
        "async def sneaky(db):" + nl
        + "    await db.execute(text('UPDATE crm_deals SET name = 1'))" + nl
    )
    assert _unguarded_raw_writes(planted, "planted.py") == ["planted.py::sneaky"]
    ignored = (
        "async def sneaky(db):" + nl
        + "    await is_mirror_mode(db, None)" + nl
        + "    await db.execute(text('UPDATE crm_deals SET name = 1'))" + nl
    )
    assert _unguarded_raw_writes(ignored, "planted.py") == ["planted.py::sneaky"]
    guarded = planted.replace(
        "await db.execute", "await assert_writable(db)" + nl + "    await db.execute",
    )
    assert _unguarded_raw_writes(guarded, "planted.py") == []
    # CRM-Q6a: a route that writes the generic record store is caught too.
    module_write = (
        "async def sneaky(db):" + nl
        + "    await db.execute(text('DELETE FROM crm_module_records'))" + nl
    )
    assert _unguarded_raw_writes(module_write, "planted.py") == ["planted.py::sneaky"]
    # CRM-C4a: a write to a studio table with no guard is caught too.
    for table in ("crm_field_defs", "crm_field_sections", "crm_convert_mappings"):
        studio_write = (
            "async def sneaky(db):" + nl
            + f"    await db.execute(text('UPDATE {table} SET label = 1'))" + nl
        )
        assert _unguarded_raw_writes(studio_write, "planted.py") == ["planted.py::sneaky"]


@_DB_GATE
async def test_a_deal_contact_unlink_on_a_mirrored_deal_is_refused(
    ns, app_engine,  # noqa: F811
) -> None:
    _set_mode(ns, "mirror")
    ids = _seed(ns, mirrored=True)
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO crm_deal_contacts (organization_id, deal_id, contact_id, "
            "is_primary) VALUES (CAST(:o AS uuid), CAST(:d AS uuid), "
            "CAST(:c AS uuid), true)"),
            {"o": ns.org_a, "d": ids["deals"], "c": ids["contacts"]})
    r = await _call(ns, _admin(ns.org_a), "DELETE",
                    f"/crm/deals/{ids['deals']}/contacts/{ids['contacts']}")
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "mirrored_record"
    with ns.admin_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM crm_deal_contacts")).scalar() == 1


@_DB_GATE
async def test_the_legacy_zoho_routes_refuse_mirror_mode(
    ns, app_engine, monkeypatch,  # noqa: F811
) -> None:
    from gateway.routes.crm import stage_metadata

    async def _meta(_client):
        return stage_metadata.Metadata(layout={"id": "1", "name": "L"}, pipelines=[{}])

    monkeypatch.setattr(stage_metadata, "fetch_metadata", _meta)
    monkeypatch.setattr(stage_metadata.import_zoho, "_client", lambda: object())
    monkeypatch.setattr(stage_metadata, "pipeline_name", lambda _p: "Standard")
    _set_mode(ns, "mirror")
    _seed(ns, mirrored=True)
    admin = _admin(ns.org_a)
    stages = await _call(ns, admin, "POST", "/crm/import/zoho/stages?apply=true")
    assert stages.status_code == 409, stages.text
    assert stages.json()["detail"]["code"] == "mirror_mode_settings"
    for body in ({}, {"dry_run": True}):
        r = await _call(ns, admin, "POST", "/crm/import/zoho", body)
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["code"] == "mirror_mode_legacy_import"


# ── CRM-C3: the overlay columns (crm_platform.md §20.6) ─────────────────────

_GATEWAY = _CRM.parents[1]

#: The overlay columns of each settings table, as §20.6 item 1 names them. The
#: admin door writes them, in Mirror mode too. The sync never writes them.
_OVERLAY = {
    "crm_deal_statuses": frozenset({
        "hidden", "ui_position", "ui_probability", "ui_color", "max_dwell_days",
    }),
    "crm_lead_statuses": frozenset({"hidden", "ui_position", "ui_probability", "ui_color"}),
    "crm_lost_reasons": frozenset({"hidden"}),
}

#: Each overlay column, and `color`, which the sync never writes either
#: (§20.6 item 7).
_OVERLAY_WORDS = re.compile(
    r"\b(" + "|".join(sorted({c for cs in _OVERLAY.values() for c in cs} | {"color"}))
    + r")\b",
)


def test_the_overlay_columns_are_exactly_these() -> None:
    """CRM-C3 done when 15: one map, named exactly."""
    from gateway.routes.crm import core

    assert {t: frozenset(cs) for t, cs in core.MIRROR_OVERLAY_COLUMNS.items()} == _OVERLAY


def _sql_strings(source: str) -> list[tuple[int, str]]:
    """``(line, text)`` of each module-level ``str`` constant, and of each literal
    argument of a ``text()`` call, in *source*.

    A Python NAME is out of scope: ``crm_sync/engine.py`` uses ``hidden`` as a
    local name for an offset-paged module, and that is not SQL.
    """
    tree = ast.parse(source)
    found: list[tuple[int, str]] = []
    for node in tree.body:
        value = getattr(node, "value", None)
        if isinstance(node, ast.Assign | ast.AnnAssign) and value is not None:
            for sub in ast.walk(value):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    found.append((sub.lineno, sub.value))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
        if name != "text":
            continue
        for arg in node.args:
            for sub in ast.walk(arg):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    found.append((sub.lineno, sub.value))
    return found



# ── CRM-C4a: the sync never names a column of the field studio ──────────────

#: The seven columns of migration 260 on ``crm_field_defs`` (§20.7). The sync
#: writes the field definitions with its own list, so it leaves these alone.
_STUDIO_COLUMNS = re.compile(
    r"\b(section_id|required|help_text|default_value|lookup_target|is_system|"
    r"retired_at)\b",
)


