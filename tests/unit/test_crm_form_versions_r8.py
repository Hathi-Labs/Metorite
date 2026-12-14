"""R8 — the draft and the old versions of a live form (CRM-FORMS WF-3c, task 6092).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-3c build
notes". Code: ``gateway/routes/crm/form_versions.py``. Migration 715.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal, through the real ``/crm`` router and the real door:

1. A saved draft moves no byte of the public page. Update does.
2. Update runs the checks of a publish and the rule of a move. A refused one
   changes nothing.
3. "Go back" then Update restores the old values. An old version changes no
   live value by itself.
4. Another org reads no version and changes none. A second editor gets 409,
   and two Updates at one time give one 200.
5. The 51st version drops the oldest one.
6. A picture of a draft stays on the shelf. A restore names a picture that is
   gone, and the Update of it is refused.
7. A post that consented to the old privacy notice is refused after an Update.
8. Flag off: 404 on each route, the same answers, and no new SQL.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_form_pictures_r8 import (  # noqa: F401 — fixtures
    _added,
    _page,
    lp,
    pics,
)
from tests.unit.test_crm_forms_r8 import (
    _admin,
    _admin_email,
    _app_dsn,
    _call,
    _code,
    _exec,
    _q,
    _rep,
    _set_mode,
)
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — a fixture
    _door,
    _fields,
    _form,
    _post_body,
    ns,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
_HITS = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
         if "CREATE TABLE IF NOT EXISTS crm_form_versions (" in p.read_text(encoding="utf-8")]


@pytest.fixture
def on(ns, monkeypatch):
    """The public form suite, with the draft of a live form on for each org."""
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "*", raising=False)
    _clear_log(ns)
    yield ns
    _clear_log(ns)


def _clear_log(p: Any) -> None:
    for org in (p.org_a, p.org_b):
        _exec(p, "DELETE FROM crm_change_log WHERE organization_id = CAST(:o AS uuid)", o=org)


async def _do(p: Any, form: dict[str, Any], method: str, rest: str, body: Any = None,
              user: Any = None) -> Any:
    return await _call(p, user or _admin(p.org_a), method, f"/forms/{form['id']}{rest}", body)


async def _save(p: Any, form: dict[str, Any], **keys: Any) -> dict[str, Any]:
    res = await _do(p, form, "PUT", "/pending", {"version": form["version"], **keys})
    assert res.status_code == 200, res.text
    return res.json()


async def _update(p: Any, form: dict[str, Any]) -> dict[str, Any]:
    res = await _do(p, form, "POST", "/update", {"version": form["version"]})
    assert res.status_code == 200, res.text
    return res.json()


async def _versions(p: Any, form: dict[str, Any], user: Any = None) -> list[dict[str, Any]]:
    res = await _do(p, form, "GET", "/versions", user=user)
    assert res.status_code == 200, res.text
    return res.json()["items"]


async def _get(p: Any, form: dict[str, Any]) -> dict[str, Any]:
    return (await _do(p, form, "GET", "")).json()


async def _public(p: Any, form: dict[str, Any]) -> tuple[int, str]:
    """The public page, with no value that is fresh at each load."""
    res = await _door(p, "GET", f"/f/{form['token']}")
    page = res.text
    for nonce in set(re.findall(r'nonce="([^"]+)"', page)):
        page = page.replace(nonce, "N")
    page = re.sub(r'("ft":\s*")[^"]+"', r'\1FT"', page)
    return res.status_code, page


def _live(form: dict[str, Any]) -> dict[str, Any]:
    """The answer of a form, with no key that a saved draft moves."""
    return {k: v for k, v in form.items() if k not in (
        "pending", "pending_by", "pending_at", "version", "updated_at", "missing_pictures", "left_out")}


def _stored(p: Any, form: dict[str, Any]) -> list[Any]:
    return _q(p, "SELECT number, content, actor_email FROM crm_form_versions "
                 "WHERE form_id = CAST(:f AS uuid) ORDER BY number", f=form["id"])


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_form_versions_r8.py" in r8_lists.must_run()


def test_the_public_door_names_no_draft_and_no_version() -> None:
    from gateway.routes.crm import public_form

    assert "pending" not in re.split(r"[^a-z_]+", public_form._FORM_COLUMNS)
    door = Path(public_form.__file__).read_text(encoding="utf-8")
    assert "crm_form_versions" not in door and ".pending" not in door


def test_a_summary_names_the_parts_of_a_form_and_no_key() -> None:
    from gateway.routes.crm import form_versions
    from gateway.routes.crm.forms import FORM_KEYS

    assert set(FORM_KEYS) <= set(form_versions.PART_WORDS)
    assert form_versions.parts_of(["fields", "target", "routing", "later_key"]) == [
        "Questions", "Where answers go", "later key"]
    # The same words as ``partsOfKeys`` of the workbench.
    words = (Path(__file__).resolve().parents[2] / "workbench/control_plane/src/app/crm/lib/forms"
             / "drafts.ts").read_text(encoding="utf-8")
    assert all(f'"{w}"' in words for w in form_versions.PART_WORDS.values())


def test_the_migration_is_one_file_and_expands_only() -> None:
    assert len(_HITS) == 1, _HITS
    sql = "\n".join(line for line in _HITS[0].read_text(encoding="utf-8").splitlines()
                    if not line.startswith("--"))
    assert "SET lock_timeout" in sql and "FORCE  ROW LEVEL SECURITY" in sql
    assert not re.search(r"\bDROP (TABLE|COLUMN)|\bRENAME\b|SET NOT NULL|\bUPDATE\b", sql)


@_DB_GATE
def test_the_migration_runs_twice_and_old_code_still_writes(on) -> None:
    sql = _HITS[0].read_text(encoding="utf-8")
    raw = on.admin_engine.raw_connection()
    try:
        raw.autocommit = True
        for _ in range(2):
            raw.cursor().execute(sql)
            # An earlier build of this file made the table with no `changed` (P3-d).
            raw.cursor().execute("ALTER TABLE crm_form_versions DROP COLUMN changed")
        raw.cursor().execute(sql)
    finally:
        raw.close()
    _q(on, "SELECT changed FROM crm_form_versions")
    _exec(on, "INSERT INTO crm_forms (organization_id, name, owner_rule, thank_you, created_by) "
              "VALUES (CAST(:o AS uuid), 'Old', '{\"kind\":\"member\",\"email\":\"a@b.test\"}', "
              "'{\"kind\":\"message\",\"text\":\"Thanks\"}', 'a@b.test')", o=on.org_a)
    assert _q(on, "SELECT pending FROM crm_forms WHERE name = 'Old'")[0].pending is None


# ── 1. No visitor sees a saved draft ────────────────────────────────────────


@_DB_GATE
async def test_a_saved_draft_moves_no_public_byte_and_an_update_does(on) -> None:
    form = await _form(on, on.org_a)
    assert form["pending"] is None
    before = await _public(on, form)
    fields = _fields({"key": "city", "label": "Which city?", "type": "text"})
    saved = await _save(on, form, name="New name", fields=fields, privacy_contact="new@shop.test",
                        thank_you={"kind": "message", "text": "Soon."},
                        allowed_origins=["https://new.shop.test"])
    assert set(saved["pending"]) == {"name", "fields", "privacy_contact", "thank_you",
                                     "allowed_origins"}
    assert saved["version"] == form["version"] + 1
    assert _live(saved) == _live(form), "no live value moved"
    assert await _public(on, form) == before
    assert _q(on, "SELECT d.allowed_origins AS o FROM public_doors d JOIN crm_forms f "
                  "ON f.door_id = d.id WHERE f.id = CAST(:f AS uuid)", f=form["id"])[0].o == []
    assert _stored(on, form) == [], "a save of a draft keeps no version"

    done = await _update(on, saved)
    assert (done["pending"], done["name"], done["version"]) == (None, "New name",
                                                                saved["version"] + 1)
    status, page = await _public(on, form)
    assert status == 200 and "Which city?" in page and "new@shop.test" in page
    assert _q(on, "SELECT d.allowed_origins AS o FROM public_doors d JOIN crm_forms f "
                  "ON f.door_id = d.id WHERE f.id = CAST(:f AS uuid)",
              f=form["id"])[0].o == ["https://new.shop.test"]


@_DB_GATE
async def test_a_put_replaces_the_draft_and_a_live_value_leaves_it(on) -> None:
    form = await _form(on, on.org_a)
    form = await _save(on, form, name="One", daily_cap=9)
    again = await _save(on, form, name="Two")
    assert again["pending"] == {"name": "Two"}
    same = await _save(on, again, name="Two")
    assert same["version"] == again["version"], "no change, so no new version of the row"
    back = await _save(on, same, name=form["name"])
    assert back["pending"] is None and back["version"] == same["version"] + 1
    # A draft of the same values as the live form is no draft.
    whole = {k: back[k] for k in ("fields", "thank_you", "owner_rule", "source_tags", "closes_at",
                                  "target", "allowed_origins", "daily_cap")}
    assert (await _save(on, back, **whole))["pending"] is None


@_DB_GATE
async def test_a_discard_drops_the_draft_only(on) -> None:
    form = await _save(on, await _form(on, on.org_a), name="Later")
    assert _code(await _do(on, form, "DELETE", "/pending?version=1")) == "version_conflict"
    res = await _do(on, form, "DELETE", f"/pending?version={form['version']}")
    assert (res.status_code, res.json()["pending"]) == (200, None), res.text
    assert _live(res.json()) == _live(form)
    res2 = await _do(on, res.json(), "DELETE", f"/pending?version={res.json()['version']}")
    assert res2.json()["version"] == res.json()["version"]
    assert (await _do(on, form, "DELETE", "/pending")).status_code == 422


# ── 2. The checks of an Update ──────────────────────────────────────────────


@_DB_GATE
async def test_an_update_runs_the_checks_of_a_publish(on) -> None:
    """The save takes it, and the publish refuses it: a lead form with no field
    that names the person, and a form with no privacy address."""
    form = await _form(on, on.org_a)
    before = await _public(on, form)
    saved = await _save(on, form, fields=[f for f in _fields() if f["key"] != "first_name"])
    res = await _do(on, saved, "POST", "/update", {"version": saved["version"]})
    assert (res.status_code, _code(res)) == (422, "required_unmapped"), res.text
    saved = await _save(on, saved, privacy_contact=None)
    res = await _do(on, saved, "POST", "/update", {"version": saved["version"]})
    assert (res.status_code, _code(res)) == (422, "privacy_contact_required"), res.text
    assert await _public(on, form) == before
    got = await _get(on, form)
    assert got["pending"] == {"privacy_contact": None} and _stored(on, form) == []


@_DB_GATE
async def test_an_update_that_moves_the_form_runs_the_rule_of_a_move(on, monkeypatch) -> None:
    from fastapi import HTTPException
    from gateway.routes.crm import forms

    asked: list[str] = []

    async def refuse(_db: Any, row: Any, _user: Any) -> None:
        asked.append(str(row.id))
        raise HTTPException(status_code=409, detail={"code": "form_live", "message": "No."})

    form = await _form(on, on.org_a)
    saved = await _save(on, form, target="deal", fields=[{k: v for k, v in f.items() if k != "maps_to"}
                                              for f in _fields()])
    assert saved["pending"]["target"] == "deal"
    monkeypatch.setattr(forms, "_check_move", refuse)
    res = await _do(on, saved, "POST", "/update", {"version": saved["version"]})
    assert (res.status_code, _code(res)) == (409, "form_live"), res.text
    assert asked == [form["id"]] and (await _get(on, form))["target"] == "lead"


@_DB_GATE
async def test_a_save_takes_no_value_that_no_save_takes(on) -> None:
    form = await _form(on, on.org_a)
    for bad in ({"name": ""}, {"daily_cap": 0}, {"token": "x"}, {"status": "closed"}, {"pending": {}},
                {"fields": [{"key": "a", "label": "A", "type": "no"}]}, {"landing": {"parts": []}},
                {"lead_pipeline_id": str(uuid.uuid4())}):
        res = await _do(on, form, "PUT", "/pending", {"version": form["version"], **bad})
        assert res.status_code in (409, 422), (bad, res.text)
    assert (await _do(on, form, "PUT", "/pending", {"name": "X"})).status_code == 422
    assert (await _do(on, form, "PUT", "/pending", [])).status_code == 422
    for rest in ("/update", "/versions/1/restore"):
        extra = {"version": form["version"], "name": "X"}
        assert (await _do(on, form, "POST", rest, extra)).status_code == 422
    got = await _get(on, form)
    assert (got["version"], got["pending"]) == (form["version"], None)


@_DB_GATE
async def test_the_states(on) -> None:
    admin = _admin(on.org_a)
    res = await _call(on, admin, "POST", "/forms", {"name": "D", "fields": _fields()})
    draft = res.json()
    for method, rest, body in (("PUT", "/pending", {"name": "X"}), ("POST", "/update", {}),
                               ("POST", "/versions/1/restore", {})):
        res = await _do(on, draft, method, rest, {"version": draft["version"], **body})
        assert (res.status_code, _code(res)) == (409, "form_not_live"), rest
    form = await _save(on, await _form(on, on.org_a), name="Later")
    paused = (await _do(on, form, "POST", "/pause")).json()
    assert paused["pending"] == {"name": "Later"}
    paused = await _update(on, paused)
    assert (paused["status"], paused["name"]) == ("paused", "Later")
    res = await _do(on, paused, "POST", "/update", {"version": paused["version"]})
    assert (res.status_code, _code(res)) == (409, "nothing_pending")
    paused = await _save(on, paused, name="Third")
    closed = (await _do(on, paused, "POST", "/close")).json()
    for method, rest, body in (("PUT", "/pending", {"name": "X"}), ("POST", "/update", {}),
                               ("POST", "/versions/1/restore", {})):
        res = await _do(on, closed, method, rest, {"version": closed["version"], **body})
        assert (res.status_code, _code(res)) == (409, "form_closed"), rest
    res = await _do(on, closed, "DELETE", f"/pending?version={closed['version']}")
    assert (res.status_code, res.json()["pending"]) == (200, None)


@_DB_GATE
async def test_a_patch_of_another_key_leaves_the_draft(on) -> None:
    form = await _save(on, await _form(on, on.org_a), name="Later", daily_cap=9)
    res = await _do(on, form, "PATCH", "", {"version": form["version"], "source_tags": ["fair"]})
    assert res.status_code == 200, res.text
    assert res.json()["pending"] == {"name": "Later", "daily_cap": 9}
    assert (res.json()["source_tags"], res.json()["name"]) == (["fair"], "Contact us")


@_DB_GATE
async def test_a_module_from_the_form_is_409_while_a_draft_waits(on) -> None:
    from gateway.routes.crm import forms

    form = await _save(on, await _form(on, on.org_a), name="Later")
    fid = form["id"]
    from acb_common.db import bind_tenant, release_tenant
    from fastapi import HTTPException
    from gateway.routes.crm.core import _tenant_session

    async def ask() -> None:
        bound = bind_tenant(on.org_a)
        try:
            async with tenant_engine_scope(_app_dsn(on)), _tenant_session() as db:
                await forms.refuse_pending(db, fid)
        finally:
            release_tenant(bound)

    with pytest.raises(HTTPException) as seen:
        await ask()
    assert seen.value.status_code == 409 and seen.value.detail["code"] == "draft_pending"
    await _do(on, form, "DELETE", f"/pending?version={form['version']}")
    await ask()
    src = (_ROOT / "apps/services/gateway/gateway/routes/crm/form_new_module.py").read_text("utf-8")
    assert src.index("await refuse_pending(") < src.index("await save_change(")


# ── 3. Go back ──────────────────────────────────────────────────────────────


@_DB_GATE
async def test_go_back_then_update_restores_the_old_page(on) -> None:
    form = await _form(on, on.org_a)
    first = await _public(on, form)
    new = await _update(on, await _save(on, form, name="New", fields=_fields(
        {"key": "city", "label": "Which city?", "type": "text"})))
    changed = await _public(on, form)
    assert changed != first
    items = await _versions(on, form)
    assert [(i["number"], i["by"], i["live"], i["changed"]) for i in items] == [
        (2, _admin_email(on.org_a), True, ["name", "fields"]), (1, None, False, None)]

    res = await _do(on, new, "POST", "/versions/1/restore", {"version": new["version"]})
    assert res.status_code == 200, res.text
    back = res.json()
    assert back["missing_pictures"] == [] and set(back["pending"]) == {"name", "fields"}
    assert _live({k: v for k, v in back.items() if k != "missing_pictures"}) == _live(new)
    assert await _public(on, form) == changed, "a restore moves no public byte"
    assert len(await _versions(on, form)) == 2

    old = await _update(on, back)
    assert await _public(on, form) == first
    assert _live(old) == _live(form)
    items = await _versions(on, form)
    assert [(i["number"], i["live"]) for i in items] == [(3, True), (2, False), (1, True)]


@_DB_GATE
async def test_an_update_and_its_change_history_row_have_one_moment(on) -> None:
    """The History dialog leaves out each row that a version shows, by its time
    (``isVersion`` of ``lib/forms/drafts.ts``, task 5671)."""
    form = await _form(on, on.org_a)
    await _update(on, await _save(on, form, name="Two"))
    res = await _call(on, _admin(on.org_a), "GET",
                      f"/change-history?area=form&entity={form['id']}")
    rows = {r["summary"]: r["at"] for r in res.json()["rows"]}
    at = [datetime.fromisoformat(v["at"]) for v in await _versions(on, form)]
    moments = {words: datetime.fromisoformat(when) in at for words, when in rows.items()}
    assert [w.split(" ")[0] for w, same in moments.items() if same] == ["Changed"], rows
    assert not any(same for w, same in moments.items() if not w.startswith("Changed"))


@_DB_GATE
async def test_the_version_before_a_patch_is_kept_too(on) -> None:
    form = await _form(on, on.org_a)
    one = await _update(on, await _save(on, form, name="One"))
    res = await _do(on, one, "PATCH", "", {"version": one["version"], "name": "Patched"})
    await _update(on, await _save(on, res.json(), name="Three"))
    assert [(v.content["name"], v.actor_email) for v in _stored(on, form)] == [
        ("Contact us", None), ("One", _admin_email(on.org_a)), ("Patched", None),
        ("Three", _admin_email(on.org_a))]


@_DB_GATE
async def test_a_restore_replaces_the_draft_and_an_unknown_one_is_409(on) -> None:
    form = await _update(on, await _save(on, await _form(on, on.org_a), name="New"))
    form = await _save(on, form, daily_cap=9)
    res = await _do(on, form, "POST", "/versions/9/restore", {"version": form["version"]})
    assert (res.status_code, _code(res)) == (409, "version_gone")
    for bad in ("0", "x", "99999999999"):
        res = await _do(on, form, "POST", f"/versions/{bad}/restore", {"version": form["version"]})
        assert res.status_code == 422, bad
    res = await _do(on, form, "POST", "/versions/1/restore", {"version": form["version"]})
    assert res.json()["pending"] == {"name": "Contact us"}


@_DB_GATE
async def test_a_version_holds_no_token_and_no_approval(on) -> None:
    form = await _update(on, await _save(on, await _form(on, on.org_a), name="New"))
    from gateway.routes.crm.forms import FORM_KEYS

    for row in _stored(on, form):
        assert set(row.content) == set(FORM_KEYS)
        said = json.dumps(row.content)
        assert form["token"] not in said and "approved" not in said
    assert form["token"] not in json.dumps(await _versions(on, form))


# ── 4. Who, and at one time ─────────────────────────────────────────────────


@_DB_GATE
async def test_another_org_reads_and_changes_nothing(on, app_engine) -> None:
    form = await _update(on, await _save(on, await _form(on, on.org_a), name="New"))
    form = await _save(on, form, name="Waits")
    other = _admin(on.org_b)
    v = {"version": form["version"]}
    for method, rest, body in (
            ("GET", "/versions", None), ("GET", "/versions/1", None),
            ("PUT", "/pending", {**v, "name": "X"}),
            ("DELETE", f"/pending?version={form['version']}", None), ("POST", "/update", v),
            ("POST", "/versions/1/restore", v)):
        assert (await _do(on, form, method, rest, body, other)).status_code == 404, rest
    assert (await _get(on, form))["pending"] == {"name": "Waits"}
    # RLS holds with no WHERE at all, for a read and for a write.
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": on.org_b})
        assert c.execute(text("SELECT count(*) FROM crm_form_versions")).scalar() == 0
        assert c.execute(text("DELETE FROM crm_form_versions")).rowcount == 0
    with pytest.raises(DBAPIError), app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": on.org_b})
        c.execute(text("INSERT INTO crm_form_versions (organization_id, form_id, number, content) "
                       "VALUES (CAST(:a AS uuid), CAST(:f AS uuid), 77, '{}'::jsonb)"),
                  {"a": on.org_a, "f": form["id"]})
    with pytest.raises(DBAPIError), app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": on.org_b})
        c.execute(text("INSERT INTO crm_form_versions (form_id, number, content) "
                       "VALUES (CAST(:f AS uuid), 77, '{}'::jsonb)"), {"f": form["id"]})


@_DB_GATE
async def test_a_rep_reads_the_versions_and_writes_nothing(on) -> None:
    form = await _update(on, await _save(on, await _form(on, on.org_a), name="New"))
    rep, v = _rep(on.org_a), {"version": form["version"]}
    assert len(await _versions(on, form, rep)) == 2
    for method, rest, body in (("PUT", "/pending", {**v, "name": "X"}), ("POST", "/update", v),
                               ("DELETE", f"/pending?version={form['version']}", None),
                               ("POST", "/versions/1/restore", v)):
        res = await _do(on, form, method, rest, body, rep)
        assert (res.status_code, _code(res)) == (403, "not_crm_admin"), rest
    _set_mode(on, on.org_a, "mirror")
    for method, rest, body in (("PUT", "/pending", {**v, "name": "X"}), ("POST", "/update", v),
                               ("DELETE", f"/pending?version={form['version']}", None),
                               ("POST", "/versions/1/restore", v)):
        assert (await _do(on, form, method, rest, body)).status_code == 409, rest
    _set_mode(on, on.org_a, "native")
    assert (await _get(on, form))["version"] == form["version"]


@_DB_GATE
async def test_a_second_editor_gets_409_on_each_write(on) -> None:
    form = await _update(on, await _save(on, await _form(on, on.org_a), name="New"))
    saved = await _save(on, form, name="Mine")
    old = {"version": form["version"]}
    for method, rest, body in (("PUT", "/pending", {**old, "name": "Yours"}),
                               ("POST", "/update", old), ("PATCH", "", {**old, "name": "Yours"}),
                               ("DELETE", f"/pending?version={form['version']}", None),
                               ("POST", "/versions/1/restore", old)):
        res = await _do(on, form, method, rest, body)
        assert (res.status_code, _code(res)) == (409, "version_conflict"), rest
    got = await _get(on, form)
    assert (got["pending"], got["version"]) == ({"name": "Mine"}, saved["version"])


async def _at_once(p: Any, form: dict[str, Any], calls: list[tuple[str, str, Any]]) -> list[Any]:
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    from tests.unit._crm_app import crm_app

    async def caller() -> Any:
        bind_tenant(p.org_a)
        return _admin(p.org_a)

    app = crm_app()
    app.dependency_overrides[get_current_user] = caller
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://crm.test") as client:
                return await asyncio.gather(*(
                    client.request(m, f"/crm/forms/{form['id']}{rest}", json=body)
                    for m, rest, body in calls))
    finally:
        release_tenant(scope)


@_DB_GATE
async def test_two_updates_at_one_time_give_one_200(on) -> None:
    form = await _save(on, await _form(on, on.org_a), name="New")
    v = {"version": form["version"]}
    got = await _at_once(on, form, [("POST", "/update", v)] * 2)
    assert sorted(r.status_code for r in got) == [200, 409]
    assert [(r.number, r.content["name"]) for r in _stored(on, form)] == [(1, "Contact us"), (2, "New")]
    # A save and an Update: never a draft that is lost with no word.
    form = await _save(on, await _get(on, form), name="Third")
    v = {"version": form["version"]}
    got = await _at_once(on, form, [("POST", "/update", v), ("PUT", "/pending", {**v, "name": "X"})])
    assert sorted(r.status_code for r in got) == [200, 409]


# ── 4b. A draft never takes a newer live change back ─────────────────────────


@_DB_GATE
async def test_a_patch_of_a_key_that_waits_is_409_and_any_other_is_not(on) -> None:
    form = await _save(on, await _form(on, on.org_a), name="Later")
    v = {"version": form["version"]}
    res = await _do(on, form, "PATCH", "", {**v, "name": "Now", "daily_cap": 7})
    assert (res.status_code, _code(res)) == (409, "draft_pending"), res.text
    assert res.json()["detail"]["keys"] == ["name"]
    assert (await _get(on, form))["daily_cap"] == form["daily_cap"], "nothing of it is saved"
    # The live value of the key is no change of it.
    res = await _do(on, form, "PATCH", "", {**v, "name": form["name"], "daily_cap": 7})
    assert (res.status_code, res.json()["daily_cap"]) == (200, 7), res.text
    assert res.json()["pending"] == {"name": "Later"}


@_DB_GATE
async def test_an_update_refuses_a_key_that_changed_live_while_the_flag_was_off(
        on, monkeypatch) -> None:
    form = await _form(on, on.org_a)
    fields = _fields({"key": "city", "label": "Which city?", "type": "text"})
    await _save(on, form, fields=fields, name="Later")
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "", raising=False)
    form = await _get(on, form)
    edited = _fields({"key": "size", "label": "Which size?", "type": "text"})
    res = await _do(on, form, "PATCH", "", {"version": form["version"], "fields": edited})
    assert res.status_code == 200, res.text
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "*", raising=False)
    form = res.json()
    before = await _public(on, form)
    # A save of the same draft does not hide it, and neither does one more edit.
    for name in ("Later", "Later still"):
        saved = await _save(on, form, fields=fields, name=name)
        res = await _do(on, saved, "POST", "/update", {"version": saved["version"]})
        assert (res.status_code, _code(res)) == (409, "live_changed"), res.text
        assert res.json()["detail"]["keys"] == ["fields"]
        form = await _get(on, saved)
    assert await _public(on, form) == before and "Which size?" in before[1]
    # The key leaves the draft, and the rest of it goes live.
    form = await _update(on, await _save(on, form, name="Later"))
    assert form["name"] == "Later" and await _public(on, form) != before
    assert [f["key"] for f in form["fields"]][-1] == "size"


@_DB_GATE
async def test_a_live_change_to_the_value_of_the_draft_is_no_refusal(on, monkeypatch) -> None:
    """Both made the same change, so an Update takes nothing back (P3-b)."""
    form = await _save(on, await _form(on, on.org_a), name="Same", source_tags=["fair"])
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "", raising=False)
    res = await _do(on, form, "PATCH", "", {"version": form["version"], "name": "Same"})
    assert res.status_code == 200, res.text
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "*", raising=False)
    form = await _update(on, await _get(on, form))
    assert (form["name"], form["source_tags"], form["pending"]) == ("Same", ["fair"], None)


@_DB_GATE
async def test_a_rebase_keeps_the_change_in_one_request(on, monkeypatch) -> None:
    """After ``live_changed`` the person keeps their own value. One PUT says so,
    so a request that fails loses no change. Another key keeps its old base."""
    form = await _save(on, await _form(on, on.org_a), name="Mine", daily_cap=9)
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "", raising=False)
    res = await _do(on, form, "PATCH", "", {"version": form["version"], "name": "Theirs",
                                            "daily_cap": 8})
    assert res.status_code == 200, res.text
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "*", raising=False)
    form = await _get(on, form)
    for bad in ("name", [1], ["token"], {"name": 1}, None):
        res = await _do(on, form, "PUT", "/pending", {"version": form["version"], "rebase": bad})
        assert res.status_code == 422, (bad, res.text)
    form = await _save(on, form, **form["pending"])
    res = await _do(on, form, "POST", "/update", {"version": form["version"]})
    assert (_code(res), sorted(res.json()["detail"]["keys"])) == ("live_changed",
                                                                  ["daily_cap", "name"])
    form = await _save(on, form, **form["pending"], rebase=["name"])
    assert form["pending"] == {"name": "Mine", "daily_cap": 9}
    res = await _do(on, form, "POST", "/update", {"version": form["version"]})
    assert (_code(res), res.json()["detail"]["keys"]) == ("live_changed", ["daily_cap"])
    form = await _update(on, await _save(on, form, **form["pending"], rebase=["daily_cap"]))
    assert (form["name"], form["daily_cap"], form["pending"]) == ("Mine", 9, None)


@_DB_GATE
async def test_the_preview_of_a_member_shows_the_draft(on, monkeypatch) -> None:
    """The card of the chat reads this page after a save of a draft (WF-6b)."""
    fields = _fields({"key": "city", "label": "Which city?", "type": "text"})
    form = await _save(on, await _form(on, on.org_a), name="Draft name", fields=fields)
    page = (await _do(on, form, "GET", "/preview")).text
    assert "Draft name" in page and "Which city?" in page
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "", raising=False)
    page = (await _do(on, form, "GET", "/preview")).text
    assert form["name"] in page and "Which city?" not in page


@_DB_GATE
async def test_a_restore_takes_the_live_values_of_now_as_its_base(on, monkeypatch) -> None:
    """Going back is a choice over the form of now, so it clears the refusal."""
    form = await _update(on, await _save(on, await _form(on, on.org_a), name="New"))
    form = await _save(on, form, name="Contact us")
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "", raising=False)
    res = await _do(on, form, "PATCH", "", {"version": form["version"], "name": "Patched"})
    assert res.status_code == 200, res.text
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "*", raising=False)
    form = await _get(on, form)
    res = await _do(on, form, "POST", "/update", {"version": form["version"]})
    assert _code(res) == "live_changed"
    res = await _do(on, form, "POST", "/versions/1/restore", {"version": form["version"]})
    assert (await _update(on, res.json()))["name"] == "Contact us"


@_DB_GATE
@pytest.mark.parametrize("key", ["fields", "thank_you", "source_tags", "closes_at", "design",
                                 "owner_rule", "allowed_origins"])
async def test_a_draft_of_each_shape_goes_live_with_no_false_refusal(on, key: str) -> None:
    """The base and the live value go through one reader, so they are equal."""
    values = {"fields": _fields({"key": "city", "label": "City", "type": "select",
                                 "options": ["A", "B"]}),
              "thank_you": {"kind": "redirect", "url": "https://shop.example/t"},
              "source_tags": ["fair"], "closes_at": "2031-01-01T00:00:00+05:30",
              "design": {"look": "bold"}, "allowed_origins": ["https://shop.example"],
              "owner_rule": {"kind": "member", "email": _admin_email(on.org_a)}}
    form = await _form(on, on.org_a)
    form = await _update(on, await _save(on, form, **{key: values[key]}))
    back = await _do(on, form, "POST", "/versions/1/restore", {"version": form["version"]})
    assert set(back.json()["pending"]) == {key}
    done = await _update(on, back.json())
    assert (await _versions(on, done))[0]["live"] is True


@_DB_GATE
async def test_a_base_of_an_older_release_is_no_change_of_the_live_form(on) -> None:
    """A later release adds a key to each question. The base lacks it."""
    form = await _save(on, await _form(on, on.org_a), fields=_fields()[:3])
    _exec(on, "UPDATE crm_forms SET pending_base = jsonb_set(pending_base, '{fields}', "
              "(SELECT jsonb_agg(f - 'placeholder' - 'options') FROM "
              "jsonb_array_elements(pending_base->'fields') f)) WHERE id = CAST(:f AS uuid)",
          f=form["id"])
    assert (await _update(on, form))["pending"] is None


# ── 4c. What the screen reads ───────────────────────────────────────────────


@_DB_GATE
async def test_the_answers_name_who_saved_and_the_list_names_the_draft(on) -> None:
    plain = await _form(on, on.org_a)
    form = await _form(on, on.org_a)
    assert (form["pending_by"], form["pending_at"]) == (None, None)
    form = await _save(on, form, name="Later")
    assert form["pending_by"] == _admin_email(on.org_a) and form["pending_at"]
    rows = (await _call(on, _rep(on.org_a), "GET", "/forms")).json()["items"]
    assert {r["id"]: r["has_pending"] for r in rows} == {plain["id"]: False, form["id"]: True}
    assert (await _call(on, _rep(on.org_b), "GET", "/forms")).json()["items"] == []
    form = await _update(on, form)
    assert (form["pending_by"], form["pending_at"]) == (None, None)
    rows = (await _call(on, _rep(on.org_a), "GET", "/forms")).json()["items"]
    assert not any(r["has_pending"] for r in rows)


@_DB_GATE
async def test_one_version_gives_its_values(on) -> None:
    form = await _update(on, await _save(on, await _form(on, on.org_a), name="New"))
    res = await _do(on, form, "GET", "/versions/1", user=_rep(on.org_a))
    assert res.status_code == 200, res.text
    got = res.json()
    assert (got["content"]["name"], got["live"], got["by"]) == ("Contact us", False, None)
    assert got["missing_pictures"] == [] and form["token"] not in res.text
    assert "landing" not in got["content"], "landing pages are off here"
    res = await _do(on, form, "GET", "/versions/9")
    assert (res.status_code, _code(res)) == (409, "version_gone")
    assert (await _do(on, form, "GET", "/versions/0")).status_code == 422


@_DB_GATE
async def test_a_restore_leaves_out_a_closing_time_that_is_past(on) -> None:
    form = await _form(on, on.org_a)
    form = await _update(on, await _save(on, form, closes_at="2031-01-01T00:00:00Z", name="New"))
    for number, when in ((1, "2020-01-01T00:00:00+00:00"), (2, "2032-01-01T00:00:00+00:00")):
        _exec(on, "UPDATE crm_form_versions SET content = jsonb_set(content, '{closes_at}', "
                  "to_jsonb(CAST(:w AS text))) WHERE form_id = CAST(:f AS uuid) AND number = :n",
              w=when, f=form["id"], n=number)
    res = await _do(on, form, "POST", "/versions/1/restore", {"version": form["version"]})
    assert (res.json()["left_out"], res.json()["pending"]) == (["closes_at"], {"name": "Contact us"})
    res = await _do(on, form, "POST", "/versions/2/restore", {"version": res.json()["version"]})
    assert (res.json()["left_out"], list(res.json()["pending"])) == ([], ["closes_at"])


@_DB_GATE
async def test_a_test_of_the_draft_reads_the_draft_and_keeps_nothing(on, monkeypatch) -> None:
    form = await _form(on, on.org_a)
    path = {"fields": {"first_name": "Mia", "email": "mia@t.test", "city": "Pune"}, "draft": True}
    res = await _do(on, form, "POST", "/test", path)
    assert (res.status_code, _code(res)) == (409, "nothing_pending"), res.text
    fields = _fields({"key": "city", "label": "City", "type": "select", "options": ["Goa"]})
    form = await _save(on, form, fields=fields, owner_rule={"kind": "member",
                                                            "email": _admin_email(on.org_a)})
    before = await _public(on, form)
    logged = _q(on, "SELECT count(*) AS n FROM crm_change_log WHERE entity_id = :f", f=form["id"])
    res = await _do(on, form, "POST", "/test", path)
    assert res.status_code == 400 and "city" in res.text, "the draft has no choice Pune"
    path["fields"]["city"] = "Goa"
    res = await _do(on, form, "POST", "/test", path)
    assert res.status_code == 200, res.text
    assert _admin_email(on.org_a) in res.text, "the owner of the draft"
    assert await _get(on, form) == form
    assert await _public(on, form) == before
    assert _q(on, "SELECT count(*) AS n FROM crm_change_log WHERE entity_id = :f",
              f=form["id"])[0].n == logged[0].n
    assert _q(on, "SELECT count(*) AS n FROM crm_leads WHERE organization_id = "
                  "CAST(:o AS uuid)", o=on.org_a)[0].n == 0
    # The draft that a publish refuses is refused here too, and off the flag there is no key.
    form = await _save(on, form, privacy_contact=None)
    res = await _do(on, form, "POST", "/test", path)
    assert _code(res) == "privacy_contact_required", res.text
    assert (await _do(on, form, "POST", "/test", {**path, "draft": "x"})).status_code == 422
    assert (await _do(on, form, "POST", "/test", {**path, "draft": False})).status_code == 200
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "", raising=False)
    res = await _do(on, form, "POST", "/test", path)
    assert (res.status_code, res.json()["detail"][0]["type"]) == (422, "extra_forbidden"), res.text


# ── 5. The most versions ────────────────────────────────────────────────────


@_DB_GATE
async def test_the_51st_version_drops_the_oldest_one(on) -> None:
    form = await _form(on, on.org_a)
    form = await _update(on, await _save(on, form, name="Two"))
    _exec(on, "INSERT INTO crm_form_versions (organization_id, form_id, number, content) "
              "SELECT organization_id, form_id, g, jsonb_set(content, '{daily_cap}', to_jsonb(g)) "
              "FROM crm_form_versions, generate_series(3, 50) g "
              "WHERE form_id = CAST(:f AS uuid) AND number = 2", f=form["id"])
    other = await _update(on, await _save(on, await _form(on, on.org_a), name="Other"))
    # The live values are not those of 50, so the Update keeps 51 and then 52.
    await _update(on, await _save(on, form, name="Last"))
    numbers = [r.number for r in _stored(on, form)]
    assert numbers == list(range(3, 53)) and len(await _versions(on, form)) == 50
    assert len(_stored(on, other)) == 2, "the other form keeps its own"


# ── 6. The pictures ─────────────────────────────────────────────────────────


@_DB_GATE
async def test_a_picture_that_is_gone_is_named_and_the_update_of_it_is_refused(
        pics, monkeypatch) -> None:
    p = pics
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "*", raising=False)
    one = await _added(p, p.org_a)
    two = await _added(p, p.org_a, b"\xff\xd8\xff\xe0" + b"k" * 60)
    form = await _form(p, p.org_a, landing=_page(one))
    form = await _update(p, await _save(p, form, landing=_page(two)))
    _exec(p, "DELETE FROM crm_form_pictures WHERE id = CAST(:i AS uuid)", i=one)
    before = await _public(p, form)
    res = await _do(p, form, "POST", "/versions/1/restore", {"version": form["version"]})
    assert res.status_code == 200, res.text
    assert res.json()["missing_pictures"] == [one]
    back = res.json()
    assert back["pending"]["landing"]["parts"][0]["id"] == one
    res = await _do(p, back, "POST", "/update", {"version": back["version"]})
    assert (res.status_code, _code(res)) == (422, "unknown_picture"), res.text
    assert await _public(p, form) == before


@_DB_GATE
async def test_the_sweep_keeps_a_picture_of_a_draft(pics, monkeypatch, app_engine) -> None:
    from gateway.routes.crm import form_pictures

    p = pics
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "*", raising=False)
    kept = await _added(p, p.org_a)
    spare = await _added(p, p.org_a, b"\xff\xd8\xff\xe0" + b"k" * 60)
    await _save(p, await _form(p, p.org_a), landing=_page(kept))
    _exec(p, "UPDATE crm_form_pictures SET uploaded_at = now() - interval '30 days'")
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": p.org_a})
        c.execute(text(form_pictures._SWEEP_SQL), {"org": p.org_a, "hours": 1})
    left = [str(r.id) for r in _q(p, "SELECT id FROM crm_form_pictures")]
    assert left == [kept] and spare not in left


@_DB_GATE
async def test_a_full_shelf_keeps_the_picture_of_a_draft_also_off_the_flag(pics, monkeypatch) -> None:
    from gateway.routes.crm import form_pictures

    p = pics
    kept = await _added(p, p.org_a)
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", p.org_a, raising=False)
    await _save(p, await _form(p, p.org_a), landing=_page(kept))
    _exec(p, "UPDATE crm_form_pictures SET uploaded_at = now() - interval '30 days'")
    monkeypatch.setattr(form_pictures, "SHELF_MAX", 1)
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", "", raising=False)
    res = await _call(p, _rep(p.org_a), "POST", "/forms/pictures", {"data": _b64(b"m")})
    assert res.status_code in (409, 422), res.text
    assert [str(r.id) for r in _q(p, "SELECT id FROM crm_form_pictures")] == [kept]


def _b64(fill: bytes) -> str:
    import base64

    return base64.b64encode(b"\xff\xd8\xff\xe0" + fill * 60).decode()


# ── 7. The privacy notice ───────────────────────────────────────────────────


@_DB_GATE
async def test_a_new_privacy_notice_never_bypasses_the_checks_of_a_post(on) -> None:
    form = await _form(on, on.org_a)
    # The visitor opened the page of before. Its draft is not their notice.
    body = _post_body(on, form, {"first_name": "Mia", "email": "mia@shop.test"})
    saved = await _save(on, form, privacy_contact="new@shop.test")
    res = await _door(on, "POST", f"/f/{form['token']}/submit", body)
    assert res.status_code == 200, "the draft moves no notice"
    await _update(on, saved)
    res = await _door(on, "POST", f"/f/{form['token']}/submit", body)
    assert (res.status_code, res.json()) == (422, {"error": "reload"}), res.text
    fresh = _post_body(on, form, {"first_name": "Mia", "email": "mia@shop.test"})
    assert (await _door(on, "POST", f"/f/{form['token']}/submit", fresh)).status_code == 200


# ── 8. The history ──────────────────────────────────────────────────────────


@_DB_GATE
async def test_each_write_logs_one_row(on) -> None:
    form = await _save(on, await _form(on, on.org_a), name="New")
    form = await _update(on, form)
    res = await _do(on, form, "POST", "/versions/1/restore", {"version": form["version"]})
    back = res.json()
    await _do(on, back, "DELETE", f"/pending?version={back['version']}")
    rows = _q(on, "SELECT action, ladder_level, reversible, summary, before, after, actor_email "
                  "FROM crm_change_log WHERE area = 'form' AND entity_id = :f "
                  "ORDER BY at DESC, id DESC LIMIT 4", f=form["id"])[::-1]
    assert {(r.action, r.ladder_level, r.reversible, r.actor_email) for r in rows} == {
        ("change", "company", False, _admin_email(on.org_a))}
    assert sorted((json.dumps(r.before, sort_keys=True), json.dumps(r.after, sort_keys=True))
                  for r in rows) == sorted((json.dumps(b), json.dumps(a)) for b, a in (
                      ({"pending": None}, {"pending": {"name": "New"}}),
                      ({"name": "Contact us"}, {"name": "New"}),
                      ({"pending": None}, {"pending": {"name": "Contact us"}}),
                      ({"pending": {"name": "Contact us"}}, {"pending": None})))
    assert all(form["token"] not in r.summary for r in rows)
    assert any(r.summary.endswith("that are not published: Form name") for r in rows)


# ── 9. The flag off ─────────────────────────────────────────────────────────


@_DB_GATE
@pytest.mark.parametrize(("drafts", "forms"), [("", "*"), ("*", "")])
async def test_the_flag_off_is_404_before_each_other_check(ns, monkeypatch, drafts, forms) -> None:
    form = await _form(ns, ns.org_a)
    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", drafts, raising=False)
    monkeypatch.setattr(get_settings(), "crm_forms_orgs", forms, raising=False)
    for user in (_admin(ns.org_a), _rep(ns.org_a)):
        for method, rest in (("GET", "/versions"), ("PUT", "/pending"), ("DELETE", "/pending"),
                             ("GET", "/versions/1"),
                             ("POST", "/update"), ("POST", "/versions/1/restore")):
            res = await _do(ns, form, method, rest, {}, user)
            assert res.status_code == 404, (rest, res.text)


@_DB_GATE
async def test_the_flag_off_runs_no_new_sql_and_the_answers_are_of_before(ns, monkeypatch) -> None:
    from sqlalchemy.engine import Engine

    monkeypatch.setattr(get_settings(), "crm_form_draft_orgs", ns.org_b, raising=False)
    seen: list[str] = []

    def note(_c: Any, _cur: Any, sql: str, *_a: Any) -> None:
        seen.append(sql)

    event.listen(Engine, "before_cursor_execute", note)
    try:
        form = await _form(ns, ns.org_a)
        res = await _do(ns, form, "PATCH", "", {"version": form["version"], "name": "Now"})
        assert res.status_code == 200 and "pending" not in res.json() and "pending" not in form
        assert "pending" not in (await _get(ns, form))
        rows = (await _call(ns, _rep(ns.org_a), "GET", "/forms")).json()["items"]
        assert rows and all("has_pending" not in r for r in rows)
        mode = (await _call(ns, _rep(ns.org_a), "GET", "/mode")).json()
        assert mode.get("form_draft") is None
        await _public(ns, form)
    finally:
        event.remove(Engine, "before_cursor_execute", note)
    assert any("crm_forms" in s for s in seen), "the listener saw the statements"
    ours = [s for s in seen if "crm_form_versions" in s or (re.search(r"\bpending\b", s)
            and "strpos" not in s)]
    assert ours == []
    mode = (await _call(ns, _rep(ns.org_b), "GET", "/mode")).json()
    assert mode["form_draft"] is True
