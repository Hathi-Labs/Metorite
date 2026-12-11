"""R8 — the Change history of the web forms (CRM-M10-UX-7a, task 5670, FX-55).

Spec: ``project-docs/specs/crm_conversational.md`` "UX-7 build notes", part
UX-7a. Code: ``gateway/routes/crm/forms.py`` (``_log_form``,
``history_values``) and ``gateway/routes/crm/change_log.py`` (the area
``form``, ``bounded`` and the ``entity`` key of the read).

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal, through the real ``/crm`` router, with two orgs:

1. Each of the 8 form write routes writes exactly one ``crm_change_log`` row:
   area ``form``, ``entity_id`` the form id, the action and the ladder of the
   build notes, ``reversible`` false. A publish of a live form and a pause of
   a paused form change nothing and log nothing.
2. A refused write (403, 404, 409, 422) writes no row. A write that fails
   after the log call rolls the row back with it.
3. ``before`` and ``after`` hold the keys of the form config only. No row
   holds a token or the approval hash. A new link stores ``old`` and ``new``.
4. A value past 60 KiB stores ``{"changed_keys": [...]}``, so the write never
   meets the 64 KiB CHECK of migration 341. Without ``bounded`` the CHECK
   refuses the same value.
5. A write through the CRM assistant logs ``via='chat'``. A UI write logs
   ``via='ui'``.
6. ``GET /crm/change-history?area=form&entity=<id>`` gives the rows of that
   form only. An admin reads each row, a member reads only their own, and a
   second org reads none.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_forms_r8 import (  # noqa: F401
    _admin,
    _admin_email,
    _app_dsn,
    _body,
    _call,
    _code,
    _draft,
    _exec,
    _q,
    _rep,
    _rep_email,
    _set_mode,
    ns,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

#: The keys that a form row may hold in ``before`` or ``after``.
_ALLOWED = {
    "name", "status", "target", "lead_pipeline_id", "deal_pipeline_id", "deal_stage_id",
    "fields", "owner_rule", "allowed_origins", "thank_you", "show_marketing_box",
    "source_tags", "daily_cap", "privacy_contact", "campaign_id", "closes_at",
    "confirmation_mail", "design", "landing", "routing",
}
_FIELD_KEYS = {"key", "label", "type", "required", "placeholder", "options", "maps_to"}


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_forms_audit_r8.py" in r8_lists.must_run()


def test_the_form_area_is_not_an_admin_area_and_has_no_undo() -> None:
    from gateway.routes import crm  # noqa: F401 — registers the Undo functions
    from gateway.routes.crm import change_log, forms

    assert change_log.AREAS["form"] == "Web form"
    assert "form" not in change_log.ADMIN_AREAS
    assert "form" not in change_log.undo_areas()
    assert set(forms.HISTORY_KEYS) == _ALLOWED
    assert set(forms.HISTORY_FIELD_KEYS) == _FIELD_KEYS


def test_bounded_keeps_a_small_value_and_names_the_keys_of_a_large_one() -> None:
    from gateway.routes.crm import change_log

    small = ({"name": "a"}, {"name": "b"})
    assert change_log.bounded(*small) == small
    big = "x" * (change_log.VALUE_MAX_BYTES + 1)
    before, after = change_log.bounded({"name": "a"}, {"name": "b", "fields": big})
    assert before == after == {"changed_keys": ["name", "fields"]}
    # A create has no before, and a delete has no after. Both stay None.
    assert change_log.bounded(None, {"fields": big}) == (None, {"changed_keys": ["fields"]})
    assert change_log.bounded({"fields": big}, None) == ({"changed_keys": ["fields"]}, None)
    # The size is the UTF-8 size: 3 bytes for each euro sign.
    euros = "€" * (change_log.VALUE_MAX_BYTES // 3 + 1)
    assert change_log.bounded(None, {"name": euros}) == (None, {"changed_keys": ["name"]})


# ── Helpers ─────────────────────────────────────────────────────────────────


@pytest.fixture
def hist(ns):
    """The form suite, with no ``crm_change_log`` row of either org before
    and after each test."""
    _purge_log(ns)
    yield ns
    _purge_log(ns)


def _purge_log(p: Any) -> None:
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
            c.execute(text("DELETE FROM crm_change_log WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})


def _rows(p: Any, org: str, form_id: str | None = None) -> list[Any]:
    sql = ("SELECT id, actor_email, via, ladder_level, area, action, entity_id, summary, "
           "before, after, reversible, before::text AS before_text, after::text AS after_text "
           "FROM crm_change_log WHERE organization_id = CAST(:o AS uuid)")
    params: dict[str, Any] = {"o": org}
    if form_id is not None:
        sql += " AND entity_id = :f"
        params["f"] = form_id
    return _q(p, sql + " ORDER BY at, id", **params)


def _count(p: Any, org: str | None = None) -> int:
    if org is None:
        return int(_q(p, "SELECT count(*) AS n FROM crm_change_log WHERE organization_id IN "
                         "(CAST(:a AS uuid), CAST(:b AS uuid))", a=p.org_a, b=p.org_b)[0].n)
    return int(_q(p, "SELECT count(*) AS n FROM crm_change_log WHERE organization_id = "
                     "CAST(:o AS uuid)", o=org)[0].n)


async def _version(p: Any, org: str, form_id: str) -> int:
    res = await _call(p, _admin(org), "GET", f"/forms/{form_id}")
    assert res.status_code == 200, res.text
    return int(res.json()["version"])


async def _one_more(p: Any, org: str, form_id: str, call: Any, status: int) -> Any:
    """Run *call*, expect *status*, and return the ONE new row of the form."""
    before = len(_rows(p, org, form_id))
    res = await call()
    assert res.status_code == status, res.text
    rows = _rows(p, org, form_id)
    assert len(rows) == before + 1, [r.summary for r in rows]
    return rows[-1]


def _assert_config_only(row: Any) -> None:
    for values in (row.before, row.after):
        if values is None:
            continue
        assert set(values) <= _ALLOWED | {"token", "changed_keys"}, sorted(values)
        for field in values.get("fields") or []:
            assert set(field) <= _FIELD_KEYS, sorted(field)
        mail = values.get("confirmation_mail")
        if isinstance(mail, dict):
            assert "approved_hash" not in mail
    assert "approved_hash" not in (row.before_text or "") + (row.after_text or "")


# ── 1. One row for each write ───────────────────────────────────────────────


@_DB_GATE
async def test_a_save_names_what_it_changed_or_writes_no_row(hist) -> None:
    """A history row can never be removed. So a PATCH of a placeholder, of the
    choices or of the campaign names that change, and a PATCH that changes no
    value writes no row."""
    p, org = hist, hist.org_a
    rep = _rep(org)
    res = await _call(p, rep, "POST", "/forms", _body(name="Quiet form"))
    assert res.status_code == 201, res.text
    fid, fields = res.json()["id"], res.json()["fields"]

    async def patch(extra: dict) -> None:
        v = await _version(p, org, fid)
        done = await _call(p, rep, "PATCH", f"/forms/{fid}", {"version": v, **extra})
        assert done.status_code == 200, done.text

    await patch({"name": "Quiet form"})
    assert len(_rows(p, org, fid)) == 1

    changed = [dict(f) for f in fields]
    changed[0]["placeholder"] = "Your first name"
    row = await _one_more(p, org, fid, lambda: _call(
        p, rep, "PATCH", f"/forms/{fid}",
        {"version": 2, "fields": changed}), 200)
    assert row.after["fields"][0]["placeholder"] == "Your first name"
    assert row.before["fields"][0]["placeholder"] != "Your first name"
    assert row.summary == 'Changed the form "Quiet form": fields'

    campaign = "11111111-1111-4111-8111-111111111111"
    row = await _one_more(p, org, fid, lambda: _call(
        p, rep, "PATCH", f"/forms/{fid}", {"version": 3, "campaign_id": campaign}), 200)
    assert row.after == {"campaign_id": campaign}


@_DB_GATE
async def test_each_write_logs_one_row_with_its_action_and_ladder(hist) -> None:
    p, org = hist, hist.org_a
    rep, admin = _rep(org), _admin(org)

    res =await _call(p, rep, "POST", "/forms", _body(name="History form"))
    assert res.status_code == 201, res.text
    fid = res.json()["id"]
    rows = _rows(p, org, fid)
    assert len(rows) == 1
    create = rows[0]
    assert (create.area, create.action, create.ladder_level, create.entity_id) == (
        "form", "create", "company", fid)
    assert create.reversible is False and create.via == "ui"
    assert create.actor_email == _rep_email(org)
    assert create.before is None and create.after["name"] == "History form"
    assert create.after["status"] == "draft"
    assert [f["key"] for f in create.after["fields"]] == ["first_name", "email", "message"]
    assert create.summary == 'Made the form "History form"'

    v = await _version(p, org, fid)
    patch = await _one_more(p, org, fid, lambda: _call(
        p, rep, "PATCH", f"/forms/{fid}", {"version": v, "name": "History form 2",
                                            "daily_cap": 40}), 200)
    assert (patch.action, patch.ladder_level) == ("change", "company")
    assert patch.before == {"name": "History form", "daily_cap": 500}
    assert patch.after == {"name": "History form 2", "daily_cap": 40}
    assert patch.summary == 'Changed the form "History form 2": name, daily_cap'

    publish = await _one_more(p, org, fid, lambda: _call(
        p, admin, "POST", f"/forms/{fid}/publish"), 200)
    assert (publish.action, publish.ladder_level) == ("change", "always_ask")
    assert publish.before == {"status": "draft"} and publish.after == {"status": "live"}
    assert publish.actor_email == _admin_email(org)

    rotate = await _one_more(p, org, fid, lambda: _call(
        p, admin, "POST", f"/forms/{fid}/rotate-token"), 200)
    assert (rotate.action, rotate.ladder_level) == ("change", "always_ask")
    assert rotate.before == {"token": "old"} and rotate.after == {"token": "new"}

    pause = await _one_more(p, org, fid, lambda: _call(
        p, admin, "POST", f"/forms/{fid}/pause"), 200)
    assert (pause.action, pause.ladder_level) == ("change", "company")
    assert pause.after == {"status": "paused"}

    resume = await _one_more(p, org, fid, lambda: _call(
        p, admin, "POST", f"/forms/{fid}/publish"), 200)
    assert (resume.ladder_level, resume.before, resume.after) == (
        "always_ask", {"status": "paused"}, {"status": "live"})

    close = await _one_more(p, org, fid, lambda: _call(
        p, admin, "POST", f"/forms/{fid}/close"), 200)
    assert (close.action, close.ladder_level, close.after) == (
        "change", "always_ask", {"status": "closed"})

    delete = await _one_more(p, org, fid, lambda: _call(
        p, admin, "DELETE", f"/forms/{fid}"), 204)
    assert (delete.action, delete.ladder_level, delete.after) == ("delete", "always_ask", None)
    assert delete.before["name"] == "History form 2" and delete.before["status"] == "closed"

    rows = _rows(p, org, fid)
    assert len(rows) == 8
    assert {r.area for r in rows} == {"form"} and {r.reversible for r in rows} == {False}
    for row in rows:
        _assert_config_only(row)
    assert _count(p, hist.org_b) == 0


@_DB_GATE
async def test_a_publish_of_a_live_form_and_a_pause_of_a_paused_form_log_nothing(hist) -> None:
    p, org = hist, hist.org_a
    admin = _admin(org)
    fid = (await _draft(p, org))["id"]
    assert (await _call(p, admin, "POST", f"/forms/{fid}/publish")).status_code == 200
    n = len(_rows(p, org, fid))
    assert (await _call(p, admin, "POST", f"/forms/{fid}/publish")).status_code == 200
    assert len(_rows(p, org, fid)) == n
    assert (await _call(p, admin, "POST", f"/forms/{fid}/pause")).status_code == 200
    assert len(_rows(p, org, fid)) == n + 1
    assert (await _call(p, admin, "POST", f"/forms/{fid}/pause")).status_code == 200
    assert len(_rows(p, org, fid)) == n + 1


# ── 2. A refused or rolled back write logs nothing ──────────────────────────


@_DB_GATE
async def test_a_refused_write_logs_no_row(hist) -> None:
    p, org = hist, hist.org_a
    rep, admin, admin_b = _rep(org), _admin(org), _admin(hist.org_b)
    draft = (await _draft(p, org, name="Refused draft"))["id"]
    live = (await _draft(p, org, name="Refused live"))["id"]
    assert (await _call(p, admin, "POST", f"/forms/{live}/publish")).status_code == 200
    n = _count(p)
    v = await _version(p, org, draft)
    refusals = (
        (rep, "POST", f"/forms/{draft}/publish", None, 403),
        (rep, "POST", f"/forms/{live}/pause", None, 403),
        (rep, "POST", f"/forms/{live}/close", None, 403),
        (rep, "POST", f"/forms/{live}/rotate-token", None, 403),
        (rep, "PATCH", f"/forms/{live}", {"version": 2, "name": "No"}, 403),
        (admin, "POST", f"/forms/{draft}/pause", None, 409),
        (admin, "POST", f"/forms/{draft}/rotate-token", None, 409),
        (admin, "DELETE", f"/forms/{live}", None, 409),
        (rep, "PATCH", f"/forms/{draft}", {"version": v + 5, "name": "Stale"}, 409),
        (rep, "PATCH", f"/forms/{draft}", {"version": v, "allowed_origins": ["http://x"]}, 422),
        (rep, "POST", "/forms", _body(allowed_origins=["ftp://nope"]), 422),
        (admin_b, "POST", f"/forms/{live}/pause", None, 404),
        (admin_b, "DELETE", f"/forms/{draft}", None, 404),
        (admin_b, "PATCH", f"/forms/{draft}", {"version": v, "name": "Taken"}, 404),
    )
    for user, method, path, body, status in refusals:
        res = await _call(p, user, method, path, body)
        assert res.status_code == status, (method, path, res.text)
        assert _count(p) == n, (method, path)
    _set_mode(p, org, "mirror")
    try:
        res = await _call(p, rep, "POST", "/forms", _body())
        assert res.status_code == 409 and _code(res) == "mirror_mode_create"
        assert _count(p) == n
    finally:
        _set_mode(p, org, "native")


@_DB_GATE
async def test_a_write_that_fails_after_the_log_call_leaves_no_row(hist, monkeypatch) -> None:
    """The row joins the transaction of the write: a failure after
    ``log_change`` rolls back the form and the row together."""
    from gateway.routes.crm import form_consent

    p, org = hist, hist.org_a

    async def broken(*_args: Any, **_kw: Any) -> str:
        raise RuntimeError("after the log call")

    monkeypatch.setattr(form_consent, "org_name", broken)
    with pytest.raises(RuntimeError, match="after the log call"):
        await _call(p, _rep(org), "POST", "/forms", _body(name="Rolled back"))
    assert _q(p, "SELECT count(*) AS n FROM crm_forms WHERE organization_id = CAST(:o AS uuid) "
                 "AND name = 'Rolled back'", o=org)[0].n == 0
    assert _count(p) == 0


# ── 3. No token, config keys only ───────────────────────────────────────────


@_DB_GATE
async def test_no_row_holds_a_token(hist) -> None:
    p, org = hist, hist.org_a
    admin = _admin(org)
    fid = (await _draft(p, org))["id"]
    res = await _call(p, admin, "POST", f"/forms/{fid}/publish")
    old = res.json()["token"]
    res = await _call(p, admin, "POST", f"/forms/{fid}/rotate-token")
    new = res.json()["token"]
    assert old and new and old != new and len(old) >= 40
    stored = _q(p, "SELECT token FROM crm_forms WHERE id = CAST(:f AS uuid)", f=fid)[0].token
    assert stored == new, "non-vacuity: the form row holds the token"
    rows = _rows(p, org, fid)
    assert len(rows) == 3
    for row in rows:
        whole = f"{row.summary}{row.before_text}{row.after_text}"
        assert old not in whole and new not in whole
        _assert_config_only(row)


@_DB_GATE
async def test_the_mail_approval_logs_the_approver_and_no_hash(hist, monkeypatch) -> None:
    p, org = hist, hist.org_a
    admin = _admin(org)
    monkeypatch.setattr(get_settings(), "crm_forms_mail_orgs", "*", raising=False)
    box = str(_exec(p, (
        "INSERT INTO email_accounts (user_id, provider, email_address, credentials_encrypted, "
        "sync_enabled, organization_id) VALUES (:u, 'microsoft', :a, 'x', true, "
        "CAST(:o AS uuid)) RETURNING id"),
        u=_admin_email(org), a=f"box-{uuid.uuid4().hex[:6]}@ux7a-r8.test", o=org).scalar())
    try:
        fid = (await _draft(p, org))["id"]
        v = await _version(p, org, fid)
        block = {"enabled": True, "subject": "Thanks", "body": "We got it.",
                 "mailbox_account_id": box}
        res = await _call(p, admin, "PATCH", f"/forms/{fid}",
                          {"version": v, "confirmation_mail": block})
        assert res.status_code == 200, res.text
        v = await _version(p, org, fid)
        row = await _one_more(p, org, fid, lambda: _call(
            p, admin, "POST", f"/forms/{fid}/confirmation-mail/approve", {"version": v}), 200)
        assert (row.action, row.ladder_level) == ("change", "always_ask")
        assert set(row.after) == {"confirmation_mail"}
        assert row.after["confirmation_mail"]["approved_by"] == _admin_email(org)
        assert row.before["confirmation_mail"]["approved_by"] is None
        stored = _q(p, "SELECT confirmation_mail FROM crm_forms WHERE id = CAST(:f AS uuid)",
                    f=fid)[0].confirmation_mail
        assert stored["approved_hash"], "non-vacuity: the form row holds the hash"
        for r in _rows(p, org, fid):
            _assert_config_only(r)
            assert stored["approved_hash"] not in f"{r.before_text}{r.after_text}"
    finally:
        _exec(p, "DELETE FROM email_accounts WHERE id = CAST(:i AS uuid)", i=box)


# ── 4. A large value ────────────────────────────────────────────────────────


def _large_body() -> dict[str, Any]:
    """A form near the body limit: 60 fields with long labels, many sites
    and tags, and a long mail text that is off. Each label and text is in
    4-byte letters, so the stored config passes 60 KiB."""
    long = "\U0001F600"
    fields = [{"key": f"f{i:02d}_" + "k" * 40, "label": long * 120, "type": "text"}
              for i in range(60)]
    origins = [f"https://{'a' * 60}.{'b' * 60}.{'c' * 60}.s{i:02d}.example" for i in range(32)]
    return _body(
        name="Large form", fields=fields, allowed_origins=origins,
        source_tags=[f"t{i:02d}" + "x" * 37 for i in range(50)],
        thank_you={"kind": "message", "text": long * 500},
        confirmation_mail={"enabled": False, "subject": long * 150, "body": long * 4000},
    )


@_DB_GATE
async def test_a_value_past_60_kib_stores_the_changed_keys(hist) -> None:
    from gateway.routes.crm import change_log, forms

    p, org = hist, hist.org_a
    body = _large_body()
    assert len(json.dumps(body, ensure_ascii=False).encode("utf-8")) < forms.MAX_BODY_BYTES
    res = await _call(p, _rep(org), "POST", "/forms", body)
    assert res.status_code == 201, res.text
    fid = res.json()["id"]
    form = _q(p, "SELECT * FROM crm_forms WHERE id = CAST(:f AS uuid)", f=fid)[0]
    size = len(json.dumps(change_log.plain(forms.history_values(form)),
                          ensure_ascii=False).encode("utf-8"))
    assert size > change_log.VALUE_MAX_BYTES, f"non-vacuity: the config is {size} bytes"
    create = _rows(p, org, fid)[-1]
    assert create.before is None
    assert set(create.after) == {"changed_keys"}
    assert set(create.after["changed_keys"]) == _ALLOWED

    admin = _admin(org)
    delete = await _one_more(p, org, fid, lambda: _call(p, admin, "DELETE", f"/forms/{fid}"), 204)
    assert set(delete.before) == {"changed_keys"} and delete.after is None


@_DB_GATE
async def test_the_check_refuses_the_same_value_without_bounded(hist) -> None:
    """Non-vacuity of the fallback: the CHECK of migration 341 is real."""
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from gateway.routes.crm import change_log
    from gateway.routes.crm.core import _tenant_session

    p, org = hist, hist.org_a
    big = {"fields": "\U0001F600" * 17000}
    scope = clear_tenant()
    try:
        bind_tenant(org)
        async with tenant_engine_scope(_app_dsn(p)):
            with pytest.raises(DBAPIError, match="crm_change_log_after_object"):
                async with _tenant_session() as db:
                    await change_log.log_change(db, _admin(org), change_log.Change(
                        area="form", action="create", summary="x", ladder="company",
                        entity_id=str(uuid.uuid4()), after=big, reversible=False))
            async with _tenant_session() as db:
                _, after = change_log.bounded(None, big)
                await change_log.log_change(db, _admin(org), change_log.Change(
                    area="form", action="create", summary="x", ladder="company",
                    entity_id=str(uuid.uuid4()), after=after, reversible=False))
    finally:
        release_tenant(scope)
    assert _count(p, org) == 1


# ── 5. Through what ─────────────────────────────────────────────────────────


@_DB_GATE
async def test_a_chat_write_logs_chat_and_a_ui_write_logs_ui(hist, monkeypatch) -> None:
    from tests.unit._crm_agent_fakes import approve
    from tests.unit.test_crm_form_tools_r8 import _M, _as_tool

    p, org = hist, hist.org_a
    approve(monkeypatch)
    admin = _admin(org)
    body = _body(name="Chat form")
    made = await _as_tool(p, admin, monkeypatch, lambda: _M.crm_create_form(
        body["name"], body["fields"], allowed_origins=body["allowed_origins"],
        source_tags=body["source_tags"], privacy_contact=body["privacy_contact"]))
    assert made.startswith("Made the draft form «Chat form»"), made
    fid = str(_q(p, "SELECT id FROM crm_forms WHERE organization_id = CAST(:o AS uuid) "
                    "AND name = 'Chat form'", o=org)[0].id)
    await _as_tool(p, admin, monkeypatch, lambda: _M.crm_publish_form(fid))
    chat = _rows(p, org, fid)
    assert [(r.action, r.via) for r in chat] == [("create", "chat"), ("change", "chat")]

    await _call(p, admin, "POST", f"/forms/{fid}/pause")
    assert _rows(p, org, fid)[-1].via == "ui"


# ── 6. The read of one form ─────────────────────────────────────────────────


async def _history(p: Any, user: Any, query: str) -> dict[str, Any]:
    res = await _call(p, user, "GET", f"/change-history{query}")
    assert res.status_code == 200, res.text
    return res.json()


@_DB_GATE
async def test_the_read_of_one_form_follows_the_reader_rule(hist) -> None:
    p, org = hist, hist.org_a
    rep, admin = _rep(org), _admin(org)
    one = (await _draft(p, org, name="Form one"))["id"]          # rep: create
    other = (await _draft(p, org, name="Form two"))["id"]        # rep: create
    v = await _version(p, org, one)
    assert (await _call(p, rep, "PATCH", f"/forms/{one}",
                        {"version": v, "name": "Form one b"})).status_code == 200
    assert (await _call(p, admin, "POST", f"/forms/{one}/publish")).status_code == 200

    query = f"?area=form&entity={one}"
    seen = await _history(p, admin, query)
    assert seen["total"] == 3
    assert [r["action"] for r in seen["rows"]] == ["change", "change", "create"], "newest first"
    assert {r["entity_id"] for r in seen["rows"]} == {one}
    assert {r["area_label"] for r in seen["rows"]} == {"Web form"}
    assert {r["can_undo"] for r in seen["rows"]} == {False}
    assert {r["reversible"] for r in seen["rows"]} == {False}

    mine = await _history(p, rep, query)
    assert mine["total"] == 2
    assert {r["actor_email"] for r in mine["rows"]} == {_rep_email(org)}

    assert (await _history(p, admin, f"?area=form&entity={other}"))["total"] == 1
    assert (await _history(p, admin, "?area=form"))["total"] == 4

    for user in (_admin(hist.org_b), _rep(hist.org_b)):
        assert (await _history(p, user, query))["total"] == 0
        assert (await _history(p, user, "?area=form"))["total"] == 0

    # The Undo of a form row is refused: no Undo reverses a form change.
    row_id = seen["rows"][0]["id"]
    res = await _call(p, admin, "POST", f"/change-history/{row_id}/undo")
    assert res.status_code == 409 and _code(res) == "not_reversible"
