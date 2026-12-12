"""R8 — who gets a new lead (CRX rung 10b, task 6195).

Spec: ``project-docs/specs/crm_complete.md`` §16 10b. Code:
``gateway/routes/crm/assign.py`` (``pick_owner`` and ``/crm/lead-assign``),
``records.create_record``, ``public_form._Owner`` and ``form_lead._insert_lead``.
Migration 760.

What this proves against a REAL Postgres, as the NON-privileged role, through the
real ``/crm`` router and the real form door, with two organizations:

1. The migration runs again.
2. Dark: 404 on each path. A rule that is stored changes no owner, and the body of
   a new lead is the body of before. The form keeps its own rule.
3. Only a CRM admin reads or saves the rules. A Mirror org reads them and saves none.
4. 9 leads at the same moment, each on its own session, go 3, 3 and 3.
5. A member who left gets none: a turn skips them, and a member rule falls through.
6. With no rule, the owner is the owner of before. An owner that the maker named
   wins, and the turn stays.
7. The rule never changes the owner of a lead that exists. A new owner clears
   the reason.
8. A rule reads the source of the lead. Each lead list has its own rules.
9. A web form lead goes through the same pick, and its own cursor stays.
10. Org A reads no rule of org B, names no member of org B, and its leads never
    take a rule of org B.
11. Each path that gives a lead a new owner clears the reason: an import row, a
    merge and a bulk edit. A lead with no reason keeps its NULL.
12. A member who is only a guest is no member of a rule, and a pick skips them.
13. A save waits for a pick that holds a row of its list, and then it ends.

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_forms_r8 import _admin, _app_dsn, _call, _exec, _q, _rep, _set_mode
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401
    _form,
    _member,
    _set_status,
    _submit,
    ns,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

PATH = "/lead-assign"
_REPO = Path(__file__).resolve().parents[2]
DOMAIN = "@assign-r8.test"
PRIYA, RAJ, SAM, RAVI = (f"{n}{DOMAIN}" for n in ("priya", "raj", "sam", "ravi"))
OUT = f"outsider{DOMAIN}"


@pytest.fixture
def la(ns, monkeypatch):
    """Both orgs Native with the forms and the rules on. Org A has four more
    members, and org B one."""
    monkeypatch.setattr(get_settings(), "crm_lead_assign_orgs", "*", raising=False)

    def wipe() -> None:
        for table in ("crm_lead_assign_rules", "crm_import_rows", "crm_import_runs",
                      "crm_deleted_records", "crm_change_log"):
            _exec(ns, f"DELETE FROM {table} WHERE organization_id = ANY("
                      "CAST(:o AS uuid[]))", o=[ns.org_a, ns.org_b])
        _exec(ns, "DELETE FROM app_user WHERE email LIKE :d", d=f"%{DOMAIN}")

    wipe()
    for email in (PRIYA, RAJ, SAM, RAVI):
        _member(ns, ns.org_a, email)
    _member(ns, ns.org_b, OUT)
    yield ns
    wipe()


async def _ok(p: Any, org: str, method: str, path: str, body: Any = None,
              status: int = 200, *, user: Any = None) -> Any:
    r = await _call(p, user or _admin(org), method, path, body)
    assert r.status_code == status, r.text
    return r.json()


async def _rules(p: Any, org: str, rules: list[dict[str, Any]],
                 pipeline_id: str | None = None) -> dict[str, Any]:
    return await _ok(p, org, "PUT", PATH, {"pipeline_id": pipeline_id, "rules": rules})


TURN = {"kind": "turn", "emails": [PRIYA, RAJ, SAM]}


async def _lead(p: Any, org: str, **body: Any) -> dict[str, Any]:
    return await _ok(p, org, "POST", "/leads", {"lead_name": "A lead", **body},
                     status=201, user=_rep(org))


def _one(p: Any, sql: str, **params: Any) -> Any:
    """A write as the superuser that returns one row."""
    with p.admin_engine.begin() as c:
        return c.execute(text(sql), params).first()


def _turn(p: Any, org: str) -> list[int]:
    return [int(r.turn) for r in _q(
        p, "SELECT turn FROM crm_lead_assign_rules WHERE organization_id = CAST(:o AS uuid) "
           "ORDER BY position", o=org)]


# ── 1. The migration ────────────────────────────────────────────────────────


async def test_r8_the_migration_runs_again(la, app_engine) -> None:
    await _rules(la, la.org_a, [TURN])
    found = [f for f in (_REPO / "infra/postgres").glob("*.sql")
             if "CREATE TABLE IF NOT EXISTS crm_lead_assign_rules" in f.read_text(encoding="utf-8")]
    assert len(found) == 1
    raw = la.admin_engine.raw_connection()
    try:
        raw.autocommit = True
        with raw.cursor() as cur:
            cur.execute(found[0].read_text(encoding="utf-8"))
    finally:
        raw.close()
    assert len((await _ok(la, la.org_a, "GET", PATH))["rules"]) == 1


# ── 2. Dark ─────────────────────────────────────────────────────────────────


async def test_r8_dark_answers_404_and_changes_no_owner_and_no_byte(
    la, app_engine, monkeypatch,
) -> None:
    before = await _lead(la, la.org_a, lead_name="Before")
    assert "owner_reason" not in before
    await _rules(la, la.org_a, [TURN])
    assert (await _ok(la, la.org_a, "GET", "/mode"))["lead_assign"] is True
    monkeypatch.setattr(get_settings(), "crm_lead_assign_orgs", "", raising=False)
    for method, body in (("GET", None), ("PUT", {"rules": []})):
        r = await _call(la, _admin(la.org_a), method, PATH, body)
        assert r.status_code == 404, (method, r.text)
    assert "lead_assign" not in await _ok(la, la.org_a, "GET", "/mode")
    after = await _lead(la, la.org_a, lead_name="Before")
    # The body of a new lead is the body of before: the same keys, the same owner.
    moving = {"id", "created_at", "updated_at", "last_activity_at"}
    assert {k: v for k, v in after.items() if k not in moving} == {
        k: v for k, v in before.items() if k not in moving}
    assert after["owner_email"] == _rep(la.org_a).email
    assert _turn(la, la.org_a) == [0]
    # The web form keeps its own rule, and the stored rules stay.
    form = await _form(la, la.org_a)
    assert (await _submit(la, form, {"first_name": "Dark", "email": "dark@x.test"})).status_code == 200
    row = _q(la, "SELECT owner_email, owner_reason FROM crm_leads WHERE email = 'dark@x.test'")[0]
    assert (row.owner_email, row.owner_reason) == (_rep(la.org_a).email.lower(), None)
    assert _turn(la, la.org_a) == [0]


# ── 3. Who may, and the Mirror ──────────────────────────────────────────────


async def test_r8_only_a_crm_admin_reads_or_saves_the_rules(la, app_engine) -> None:
    for method, body in (("GET", None), ("PUT", {"rules": [TURN]})):
        r = await _call(la, _rep(la.org_a), method, PATH, body)
        assert r.status_code == 403, (method, r.text)
    assert _turn(la, la.org_a) == []
    saved = await _rules(la, la.org_a, [TURN])
    assert [r["emails"] for r in saved["rules"]] == [[PRIYA, RAJ, SAM]]
    assert saved["rules"][0]["next"] == PRIYA


async def test_r8_a_mirror_reads_the_rules_and_saves_none(la, app_engine) -> None:
    await _rules(la, la.org_a, [TURN])
    _set_mode(la, la.org_a, "mirror")
    assert len((await _ok(la, la.org_a, "GET", PATH))["rules"]) == 1
    r = await _call(la, _admin(la.org_a), "PUT", PATH, {"rules": []})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "mirror_mode_settings"
    assert "lead_assign" not in await _ok(la, la.org_a, "GET", "/mode")
    assert len(_turn(la, la.org_a)) == 1


async def test_r8_a_save_checks_each_rule(la, app_engine) -> None:
    cases = [
        ([{"kind": "turn", "emails": [PRIYA]}, TURN], "rule_after_rest"),
        ([{"kind": "member", "emails": [PRIYA, RAJ]}], "rule_members"),
        ([{"kind": "turn", "emails": [PRIYA, PRIYA.upper()]}], "rule_members"),
        ([{"field": "lead_source", "kind": "member", "emails": [PRIYA]}], "rule_match"),
        ([{"field": "source", "value": "fax", "kind": "member", "emails": [PRIYA]}],
         "rule_match"),
        ([{"kind": "member", "emails": ["nobody@x.test"]}], "not_a_member"),
    ]
    for rules, code in cases:
        r = await _call(la, _admin(la.org_a), "PUT", PATH, {"rules": rules})
        assert r.status_code == 422 and r.json()["detail"]["code"] == code, (rules, r.text)
    assert _turn(la, la.org_a) == []


# ── 4. Nine at once ─────────────────────────────────────────────────────────


async def test_r8_nine_leads_at_the_same_moment_go_three_three_and_three(
    la, app_engine, monkeypatch,
) -> None:
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.crm import assign
    from gateway.routes.crm.core import LEADS, LeadIn
    from gateway.routes.crm.records import create_record

    await _rules(la, la.org_a, [TURN])
    real_live = assign._live

    async def slow_live(*args: Any) -> set[str]:
        # The read of the members, between the lock and the move, takes time.
        # Without the lock, two leads would read one cursor.
        found = await real_live(*args)
        await asyncio.sleep(0.05)
        return found

    monkeypatch.setattr(assign, "_live", slow_live)
    async with tenant_engine_scope(_app_dsn(la)):
        token = bind_tenant(la.org_a)
        try:
            made = await asyncio.gather(*(
                create_record(LEADS, LeadIn(lead_name=f"Rush {n}"), _rep(la.org_a))
                for n in range(9)))
        finally:
            release_tenant(token)
    owners = [m["owner_email"] for m in made]
    assert sorted(owners.count(e) for e in (PRIYA, RAJ, SAM)) == [3, 3, 3], owners
    assert {m["owner_reason"] for m in made} == {"Rule 1: the rest, in turn"}
    assert _turn(la, la.org_a) == [0]


# ── 5. A member who left ────────────────────────────────────────────────────


async def test_r8_a_member_who_left_gets_none(la, app_engine) -> None:
    await _rules(la, la.org_a, [
        {"field": "lead_source", "value": "Expo", "kind": "member", "emails": [RAVI]}, TURN])
    _set_status(la, la.org_a, RAJ, "removed")
    _set_status(la, la.org_a, RAVI, "suspended")
    owners = [(await _lead(la, la.org_a, lead_source="Expo"))["owner_email"] for _ in range(4)]
    assert owners == [PRIYA, SAM, PRIYA, SAM]
    assert RAJ not in owners and RAVI not in owners
    # Each member of a turn gone: the owner of before.
    _set_status(la, la.org_a, PRIYA, "removed")
    _set_status(la, la.org_a, SAM, "removed")
    lead = await _lead(la, la.org_a)
    assert lead["owner_email"] == _rep(la.org_a).email and "owner_reason" not in lead


# ── 6. No rule, and the owner that the maker named ──────────────────────────


async def test_r8_no_rule_keeps_the_owner_of_before(la, app_engine) -> None:
    lead = await _lead(la, la.org_a)
    assert lead["owner_email"] == _rep(la.org_a).email and "owner_reason" not in lead
    # A rule that fits no lead is no rule for it.
    await _rules(la, la.org_a, [
        {"field": "lead_source", "value": "Expo", "kind": "member", "emails": [PRIYA]}])
    lead = await _lead(la, la.org_a, lead_source="Web")
    assert lead["owner_email"] == _rep(la.org_a).email and "owner_reason" not in lead


async def test_r8_an_owner_that_the_maker_named_wins(la, app_engine) -> None:
    await _rules(la, la.org_a, [TURN])
    named = await _lead(la, la.org_a, owner_email=RAVI)
    assert named["owner_email"] == RAVI and "owner_reason" not in named
    nobody = await _lead(la, la.org_a, owner_email=None)
    assert nobody["owner_email"] is None and "owner_reason" not in nobody
    assert _turn(la, la.org_a) == [0]
    assert (await _lead(la, la.org_a))["owner_email"] == PRIYA


# ── 7. A lead that exists ───────────────────────────────────────────────────


async def test_r8_the_rule_never_changes_a_lead_that_exists(la, app_engine) -> None:
    old = await _lead(la, la.org_a, email="old@x.test")
    await _rules(la, la.org_a, [TURN])
    changed = await _ok(la, la.org_a, "PATCH", f"/leads/{old['id']}", {"lead_source": "Expo"},
                        user=_rep(la.org_a))
    assert changed["owner_email"] == old["owner_email"] and "owner_reason" not in changed
    # A form post that finds the lead links to it, and its owner stays.
    form = await _form(la, la.org_a)
    assert (await _submit(la, form, {"first_name": "Old", "email": "old@x.test"})).status_code == 200
    row = _q(la, "SELECT owner_email, owner_reason FROM crm_leads WHERE id = CAST(:i AS uuid)",
             i=old["id"])[0]
    assert (row.owner_email, row.owner_reason) == (old["owner_email"], None)
    assert _turn(la, la.org_a) == [0]
    # A new owner clears the reason of the rule.
    new = await _lead(la, la.org_a)
    assert new["owner_reason"] == "Rule 1: the rest, in turn"
    moved = await _ok(la, la.org_a, "PATCH", f"/leads/{new['id']}", {"owner_email": SAM},
                      user=_rep(la.org_a))
    assert moved["owner_email"] == SAM and "owner_reason" not in moved


# ── 8. The source, and one list for each lead pipeline ──────────────────────


async def test_r8_a_rule_reads_the_source_and_each_list_has_its_own(la, app_engine) -> None:
    pipe = str(_one(la, "INSERT INTO crm_pipelines (organization_id, name, kind) VALUES "
                        "(CAST(:o AS uuid), 'Dealers', 'lead') RETURNING id", o=la.org_a).id)
    _exec(la, "INSERT INTO crm_lead_pipeline_stages (organization_id, pipeline_id, status_id, "
              "position) SELECT organization_id, CAST(:pl AS uuid), id, position FROM "
              "crm_lead_statuses WHERE organization_id = CAST(:o AS uuid)", pl=pipe, o=la.org_a)
    await _rules(la, la.org_a, [
        {"field": "lead_source", "value": " expo ", "kind": "member", "emails": [PRIYA]},
        {"field": "source", "value": "agent", "kind": "member", "emails": [RAVI]},
        {"kind": "member", "emails": [RAJ]}])
    await _rules(la, la.org_a, [{"kind": "member", "emails": [SAM]}], pipeline_id=pipe)
    expo = await _lead(la, la.org_a, lead_source="EXPO")
    assert (expo["owner_email"], expo["owner_reason"]) == (PRIYA, "Rule 1: source expo")
    chat = await _lead(la, la.org_a, source="agent")
    assert (chat["owner_email"], chat["owner_reason"]) == (RAVI, "Rule 2: came from the chat")
    rest = await _lead(la, la.org_a, lead_source="Web")
    assert (rest["owner_email"], rest["owner_reason"]) == (RAJ, "Rule 3: the rest")
    dealer = await _lead(la, la.org_a, lead_source="Expo", pipeline_id=pipe)
    assert (dealer["owner_email"], dealer["owner_reason"]) == (SAM, "Rule 1: the rest")
    read = await _ok(la, la.org_a, "GET", f"{PATH}?pipeline_id={pipe}")
    assert [r["emails"] for r in read["rules"]] == [[SAM]]
    assert len((await _ok(la, la.org_a, "GET", PATH))["rules"]) == 3
    # The card reads the reason on the lead.
    card = await _ok(la, la.org_a, "GET", f"/leads/{expo['id']}", user=_rep(la.org_a))
    assert card["owner_reason"] == "Rule 1: source expo"


# ── 9. The web form ─────────────────────────────────────────────────────────


async def test_r8_a_form_lead_goes_through_the_same_pick(la, app_engine) -> None:
    form = await _form(la, la.org_a, owner_rule={"kind": "round_robin",
                                                 "emails": [_rep(la.org_a).email, SAM]})
    await _rules(la, la.org_a, [{"kind": "turn", "emails": [PRIYA, RAJ]}])
    for n in range(3):
        r = await _submit(la, form, {"first_name": f"Visitor {n}", "email": f"v{n}@x.test"})
        assert r.status_code == 200, r.text
    rows = _q(la, "SELECT l.owner_email, l.owner_reason, (SELECT t.created_by FROM "
                  "crm_activities t WHERE t.lead_id = l.id AND t.type = 'task') AS task "
                  "FROM crm_leads l WHERE l.organization_id = CAST(:o AS uuid) "
                  "ORDER BY l.created_at, l.id", o=la.org_a)
    assert [(r.owner_email, r.task) for r in rows] == [
        (PRIYA, PRIYA), (RAJ, RAJ), (PRIYA, PRIYA)]
    assert {r.owner_reason for r in rows} == {"Rule 1: the rest, in turn"}
    # The form's own cursor did not move.
    assert int(_q(la, "SELECT rr_cursor FROM crm_forms WHERE id = CAST(:f AS uuid)",
                  f=form["id"])[0].rr_cursor) == 0


# ── 10. Two companies ───────────────────────────────────────────────────────


async def test_r8_org_a_never_reads_or_takes_a_rule_of_org_b(la, app_engine) -> None:
    await _rules(la, la.org_b, [{"kind": "member", "emails": [OUT]}])
    assert (await _ok(la, la.org_a, "GET", PATH))["rules"] == []
    r = await _call(la, _admin(la.org_a), "PUT", PATH,
                    {"rules": [{"kind": "member", "emails": [OUT]}]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "not_a_member"
    lead = await _lead(la, la.org_a)
    assert lead["owner_email"] == _rep(la.org_a).email and "owner_reason" not in lead
    # The rows of org B are there, and the bound session of org A sees none.
    assert len(_turn(la, la.org_b)) == 1
    with app_engine.connect() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, false)"), {"o": la.org_a})
        seen = c.execute(text("SELECT count(*) FROM crm_lead_assign_rules")).scalar()
    assert seen == 0
    # A lead pipeline of org B is no list of org A.
    pipe = str(_one(la, "INSERT INTO crm_pipelines (organization_id, name, kind) VALUES "
                        "(CAST(:o AS uuid), 'B', 'lead') RETURNING id", o=la.org_b).id)
    r = await _call(la, _admin(la.org_a), "GET", f"{PATH}?pipeline_id={pipe}")
    assert r.status_code == 404, r.text


# ── 11. Each path that changes the owner clears the reason ──────────────────


def _reason(p: Any, lead_id: str) -> tuple[Any, Any]:
    row = _q(p, "SELECT owner_email, owner_reason FROM crm_leads WHERE id = CAST(:i AS uuid)",
             i=lead_id)[0]
    return row.owner_email, row.owner_reason


async def _ruled(p: Any, **body: Any) -> dict[str, Any]:
    """A lead that the one member rule gave to Priya, with its reason."""
    await _rules(p, p.org_a, [{"kind": "member", "emails": [PRIYA]}])
    lead = await _lead(p, p.org_a, **body)
    assert (lead["owner_email"], lead["owner_reason"]) == (PRIYA, "Rule 1: the rest")
    return lead


async def test_r8_an_import_row_with_an_owner_clears_the_reason(
        la, app_engine, monkeypatch) -> None:
    """Mutation: drop the CASE of ``core.update_row`` and the reason stays."""
    from gateway.routes.crm import imports

    from tests.unit.test_crm_imports_r8 import _import

    monkeypatch.setattr(get_settings(), "crm_import_orgs", "*", raising=False)
    monkeypatch.setattr(imports, "_spawn", lambda _org, _run: None)
    lead = await _ruled(la, email="imp@x.test")
    other = await _ruled(la, email="same@x.test")
    raw = f"Name,Email,Owner\nImp,imp@x.test,{SAM}\nSame,same@x.test,{PRIYA}\n"
    done = await _import(la, la.org_a, raw, patch={"on_match": "update"})
    assert done["counts"]["changed"] >= 1, done
    assert _reason(la, lead["id"]) == (SAM, None)
    # The same owner is no new owner, so the reason stays.
    assert _reason(la, other["id"]) == (PRIYA, "Rule 1: the rest")


async def test_r8_a_merge_that_takes_the_other_owner_clears_the_reason(
        la, app_engine, monkeypatch) -> None:
    from tests.unit.test_crm_merge_r8 import _merge

    monkeypatch.setattr(get_settings(), "crm_merge_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", "*", raising=False)
    kept = await _ruled(la, email="m1@x.test")
    other = await _ok(la, la.org_a, "POST", "/leads",
                      {"lead_name": "Other", "email": "m2@x.test", "owner_email": SAM},
                      status=201, user=_rep(la.org_a))
    await _merge(la, la.org_a, "leads", kept["id"], other["id"], "owner_email")
    assert _reason(la, kept["id"]) == (SAM, None)


async def test_r8_a_bulk_edit_and_a_patch_clear_the_reason_and_keep_a_null(
        la, app_engine, monkeypatch) -> None:
    from gateway.routes.crm import bulk_edit

    from tests.unit.test_crm_bulk_edit_r8 import _bulk, _yes

    monkeypatch.setattr(get_settings(), "crm_bulk_edit_orgs", "*", raising=False)
    monkeypatch.setattr(bulk_edit, "is_admin", _yes)
    ruled = await _ruled(la)
    named = await _ok(la, la.org_a, "POST", "/leads", {"lead_name": "Named", "owner_email": RAJ},
                      status=201, user=_rep(la.org_a))
    await _bulk(la, la.org_a, "leads", {"field": "owner_email", "value": SAM})
    assert _reason(la, ruled["id"]) == (SAM, None)
    assert _reason(la, named["id"]) == (SAM, None)
    # The chat writes through the same PATCH: the case of an address is no new owner.
    again = await _ruled(la)
    await _ok(la, la.org_a, "PATCH", f"/leads/{again['id']}", {"owner_email": PRIYA.upper()},
              user=_rep(la.org_a))
    assert _reason(la, again["id"])[1] == "Rule 1: the rest"


# ── 12. A guest ─────────────────────────────────────────────────────────────


def _guest(p: Any, org: str, email: str) -> None:
    """*email* holds the role guest of *org*, and no other role."""
    with p.admin_engine.begin() as c:
        c.execute(text("INSERT INTO org_role (organization_id, slug, display_name, is_system, "
                       "rank) VALUES (CAST(:o AS uuid), 'guest', 'Guest', true, 40) "
                       "ON CONFLICT (organization_id, slug) DO NOTHING"), {"o": org})
        c.execute(text("DELETE FROM user_role WHERE user_id = (SELECT id FROM app_user "
                       "WHERE email = :e)"), {"e": email})
        c.execute(text("INSERT INTO user_role (user_id, role_id, organization_id) SELECT u.id, "
                       "r.id, r.organization_id FROM "
                       "app_user u, org_role r WHERE u.email = :e AND r.organization_id = "
                       "CAST(:o AS uuid) AND r.slug = 'guest'"), {"e": email, "o": org})


async def test_r8_a_guest_is_no_member_of_a_rule_and_a_pick_skips_one(la, app_engine) -> None:
    await _rules(la, la.org_a, [TURN])
    _guest(la, la.org_a, RAJ)
    r = await _call(la, _admin(la.org_a), "PUT", PATH,
                    {"rules": [{"kind": "member", "emails": [RAJ]}]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "not_a_member"
    owners = [(await _lead(la, la.org_a))["owner_email"] for _ in range(4)]
    assert owners == [PRIYA, SAM, PRIYA, SAM]


# ── 13. One lock order ──────────────────────────────────────────────────────


async def test_r8_a_save_holds_the_rows_that_a_pick_holds(la, app_engine) -> None:
    """A save waits for a pick that holds a row, and then it ends. The save locks
    the rows in ``(position, id)`` order, as a pick does (``_SAVE_HOLD_SQL``), so
    the two cannot deadlock. This test proves the wait and the end, not the order."""
    await _rules(la, la.org_a, [TURN])
    rule = _q(la, "SELECT id FROM crm_lead_assign_rules WHERE organization_id = "
                  "CAST(:o AS uuid)", o=la.org_a)[0]
    conn = la.admin_engine.connect()
    tx = conn.begin()
    try:
        # The lock that a pick takes on the row of its turn.
        conn.execute(text("SELECT turn FROM crm_lead_assign_rules WHERE id = CAST(:i AS uuid) "
                          "FOR UPDATE"), {"i": str(rule.id)})
        save = asyncio.create_task(_rules(la, la.org_a, [{"kind": "member", "emails": [SAM]}]))
        await asyncio.sleep(1.0)
        assert not save.done(), "the save did not wait for the row of the pick"
    finally:
        tx.commit()
        conn.close()
    out = await asyncio.wait_for(save, timeout=20)
    assert [r["emails"] for r in out["rules"]] == [[SAM]]
