"""STU BRAIN-8c (task 6612), R8: a Studio app changes a deal and adds a task, after a card.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-8c.md``. The seeder and the calls
are those of ``test_studio_door_op_r8.py``: the REAL gateway app through
``httpx.ASGITransport``, on a private promoted catalog, as a role with no
superuser right and no BYPASSRLS. So the real CRM and Projects routes decide.

Run (one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_core_writes_r8.py -v -rs

Without the database every test SKIPS. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import re
import uuid
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")

import gateway.routes.crm
import gateway.routes.projects  # noqa: F401
from acb_auth import AgentScope, direct_proof, get_current_user
from acb_auth import access as access_module
from acb_auth.access import invalidate as invalidate_access
from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.no_person import no_person_scope
from fastapi import HTTPException, Request
from gateway.routes.studio import core_write, door_op, invoke
from gateway.studio import packages_store
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database
from tests.unit.test_mcp_edge_writes import _DB_GATE, _URL, _drop_database
from tests.unit.test_studio_door_op_r8 import INTERNAL, _audits, _in_scope, _Seeder, _send
from tests.unit.test_studio_draft_live_r8 import go_live

pytestmark = _DB_GATE

DOMAIN = "stubrain8c.test"
OWNER, VIEWER, NOCRM, STRANGER = (
    f"{n}@{DOMAIN}" for n in ("owner", "viewer", "nocrm", "stranger"))
_ROLE, _PW = "acb_app_stubrain8c", "stubrain8c_scratch_pw"
PROOF_KEY = "r8-core-write-key-" + "k" * 30
UNKNOWN_WORDS = "does not know if this change ran"

MANIFEST: dict[str, Any] = {
    "studio": 1, "id": "mover", "name": "Deal mover", "purpose": "Move deals.",
    "objects": [{"name": "note", "fields": [{"key": "text", "type": "text"}]}],
    "actions": [{"id": "deal", "uses": "crm.get_deal"},
                {"id": "refresh", "uses": "crm.update_deal"},
                {"id": "todo", "uses": "projects.create_task"},
                {"id": "keep", "uses": "object:note.create"}],
}


def _stage(s: _Seeder, name: str, position: int, kind: str = "ongoing") -> str:
    return str(s.one("INSERT INTO crm_deal_statuses (organization_id, name, type, position,"
                     " probability) VALUES (CAST(:o AS uuid), :n, :k, :p, 50) RETURNING id",
                     o=s.org, n=name, k=kind, p=position))


def _deal(s: _Seeder, name: str, stage: str) -> str:
    return str(s.one("INSERT INTO crm_deals (organization_id, name, status_id, amount)"
                     " VALUES (CAST(:o AS uuid), :n, CAST(:s AS uuid), 12000) RETURNING id",
                     o=s.org, n=name, s=stage))


def _project(s: _Seeder, name: str, *subjects: str) -> str:
    pid = str(s.one("INSERT INTO pm_projects (organization_id, name, created_by, owns_statuses)"
                    " VALUES (CAST(:o AS uuid), :n, :e, true) RETURNING id",
                    o=s.org, n=name, e=OWNER))
    child = str(s.one("INSERT INTO pm_projects (organization_id, name, created_by, parent_project_id)"
                      " VALUES (CAST(:o AS uuid), :n, :e, CAST(:p AS uuid)) RETURNING id",
                      o=s.org, n=f"{name} board", e=OWNER, p=pid))
    s.one("INSERT INTO pm_task_statuses (organization_id, project_id, name, category, position)"
          " VALUES (CAST(:o AS uuid), CAST(:p AS uuid), 'To do', 'todo', 10) RETURNING id",
          o=s.org, p=pid)
    for who in subjects:
        s.one("INSERT INTO pm_project_grants (organization_id, project_id, subject, created_by)"
              " VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :s, :e) RETURNING project_id",
              o=s.org, p=pid, s=who, e=OWNER)
    return child


@pytest.fixture(scope="module")
def world():
    if not _URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_stubrain8c"
    _clone_promoted_database(admin_url, dedicated)
    url = admin_url.set(database=dedicated)
    eng = create_engine(url, future=True)
    with create_engine(url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{_ROLE}')"
                       f" THEN CREATE ROLE {_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_ROLE} WITH LOGIN PASSWORD '{_PW}' "
                      "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        for grant in (f'CONNECT ON DATABASE "{dedicated}"', "USAGE ON SCHEMA public",
                      "SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public",
                      "USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public",
                      "EXECUTE ON ALL FUNCTIONS IN SCHEMA public"):
            c.execute(text(f"GRANT {grant} TO {_ROLE}"))
    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for org, slug in ((org_a, "stubrain8ca"), (org_b, "stubrain8cb")):
            c.execute(text("INSERT INTO organization (id, slug, display_name)"
                           " VALUES (:id, :s, :s)"), {"id": org, "s": slug})
    a, b = _Seeder(eng, org_a), _Seeder(eng, org_b)
    full = ["feature:studio", "feature:crm", "feature:projects"]
    a.member(OWNER, full)
    a.member(VIEWER, full)
    a.member(NOCRM, ["feature:studio"])
    b.member(STRANGER, full)
    for s in (a, b):
        s.one("INSERT INTO crm_settings (organization_id, access) VALUES (CAST(:o AS uuid),"
              " 'everyone') ON CONFLICT (organization_id) DO UPDATE SET access = 'everyone'"
              " RETURNING organization_id", o=s.org)
    w = SimpleNamespace(admin=eng, a=org_a, b=org_b, dedicated=dedicated, s=a,
                        new=_stage(a, "New enquiry", 600), won=_stage(a, "Order placed", 610),
                        signed=_stage(a, "Signed", 620, "won"), dead=_stage(a, "Gone", 630, "lost"),
                        board=_project(a, "Oven works", OWNER, VIEWER),
                        secret_board=_project(a, "Owner only", OWNER))
    w.app_dsn = admin_url.set(database=dedicated, username=_ROLE,
                              password=_PW).render_as_string(hide_password=False)

    async def _setup() -> None:
        async with tenant_engine_scope(w.app_dsn):
            for name, org, member in (("pkg", org_a, OWNER), ("pkg_alone", org_a, OWNER),
                                      ("pkg_b", org_b, STRANGER)):
                async with tenant_session(org) as db:
                    made = await packages_store.create_package(
                        db, member, MANIFEST, author=packages_store.NO_HISTORY)
                    await go_live(db, member, made.id)
                setattr(w, name, str(made.id))

    asyncio.run(_setup())
    version = a.one("SELECT max(version) FROM app_versions WHERE app_id = CAST(:p AS uuid)",
                    p=w.pkg)
    a.one("INSERT INTO package_install (organization_id, app_id, version, scope_kind,"
          " scope_subject, installed_by) VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :v, 'org',"
          " 'org', :e) RETURNING id", o=org_a, p=w.pkg, v=version, e=OWNER)
    yield w
    eng.dispose()
    _drop_database(admin_url, dedicated)


@pytest.fixture
def live(monkeypatch, world):
    settings = get_settings()
    for name in ("studio_orgs", "studio_door_ops_orgs", "studio_core_reads_orgs", "crm_orgs",
                 "package_host_orgs", "app_requests_orgs", "studio_core_writes_orgs",
                 "studio_screen_click_writes_orgs"):
        monkeypatch.setattr(settings, name, "*", raising=False)
    monkeypatch.setattr(settings, "crm_enabled", True, raising=False)
    monkeypatch.setattr(settings, "agent_access_enabled", True, raising=False)
    monkeypatch.setattr(settings, "studio_direct_key", PROOF_KEY, raising=False)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_module, "_tables_missing", False)
    invalidate_access()
    yield world
    invalidate_access()
    # The cap of open requests (20 for one member) must not join two tests.
    with world.admin.begin() as c:
        c.execute(text("UPDATE pm_agent_runs SET status = 'completed', ended_at = now()"
                       " WHERE app = 'studio' AND status IN ('awaiting', 'in_progress')"))


@pytest.fixture
def deal(live):
    """A fresh deal for one test, in the stage New enquiry."""
    return _deal(live.s, "Oven order", live.new)


def _path(pid: str, action: str, query: str = "") -> str:
    return f"/studio/apps/{pid}/actions/{action}{query}"


async def _ask(live, who, action, args, pid=None) -> httpx.Response:
    return await _send(live, who, "POST", _path(pid or live.pkg, action, "?ask=1"), args)


async def _raw_ask(live, who, action, body: bytes) -> httpx.Response:
    from gateway.main import app as gateway_app

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.post(_path(live.pkg, action, "?ask=1"), content=body, headers={
                "Authorization": f"Bearer {INTERNAL}", "X-User-Email": who,
                "Content-Type": "application/json"})
    return await _in_scope(live, go)


async def _decide(live, who, rid, decision="approve") -> httpx.Response:
    r = await _send(live, who, "POST", f"/agent-access/requests/{rid}/decision",
                    {"decision": decision, "idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 200, r.text
    return r


async def _request(live, who, rid) -> dict[str, Any]:
    r = await _send(live, who, "GET", f"/agent-access/requests/{rid}")
    assert r.status_code == 200, r.text
    return r.json()


async def _spend(live, who, action, rid, body=None, pid=None) -> httpx.Response:
    return await _send(live, who, "POST",
                       _path(pid or live.pkg, action, f"?request_id={rid}"), body or {})


async def _approved(live, who, action, args) -> str:
    r = await _ask(live, who, action, args)
    assert r.status_code == 202, r.text
    rid = r.json()["request_id"]
    await _decide(live, who, rid)
    return rid


def _row(live, table: str, rid: str) -> dict[str, Any]:
    with live.admin.connect() as c:
        got = c.execute(text(f"SELECT * FROM {table} WHERE id = CAST(:i AS uuid)"), {"i": rid})
        return dict(got.mappings().one())


def _count(live, sql: str, **p) -> int:
    with live.admin.connect() as c:
        return int(c.execute(text(sql), p).scalar())


def _tasks(live, title: str) -> int:
    return _count(live, "SELECT count(*) FROM pm_tasks WHERE title = :t", t=title)


def _open(live) -> int:
    return _count(live, "SELECT count(*) FROM pm_agent_runs WHERE app = 'studio'")


# ── The ask and the card ───────────────────────────────────────────────────


async def test_an_ask_writes_nothing_and_the_card_shows_names(live, deal):
    before = _row(live, "crm_deals", deal)
    r = await _ask(live, OWNER, "refresh", {"record_id": deal, "status_id": live.won,
                                            "amount": 15000, "next_step": "Send the offer"})
    assert r.status_code == 202, r.text
    assert r.json()["state"] == "awaiting"
    assert _row(live, "crm_deals", deal) == before
    card = (await _request(live, OWNER, r.json()["request_id"]))["card"]
    # The server writes the title, and it holds no name of a record and no word of the app.
    assert card["title"] == "Change a CRM deal."
    assert card["class_line"] == "You can undo this in the CRM."
    assert card["app_name"] == "Deal mover"
    assert card["change"]["place"] == {"label": "Deal", "name": "Oven order"}
    rows = {row["key"]: row for row in card["change"]["rows"]}
    assert (rows["status_id"]["old"], rows["status_id"]["new"]) == ("New enquiry", "Order placed")
    assert (rows["amount"]["old"], rows["amount"]["new"]) == (12000, 15000)
    # P3-4: the call names no currency, so the card shows the currency of the deal.
    assert (rows["amount"]["old_unit"], rows["amount"]["unit"]) == ("INR", "INR")
    # P2-2: what the CRM does by itself on a normal move.
    assert card["change"]["notes"] == [core_write.MOVES_LINE, core_write.PROBABILITY_LINE]
    assert (rows["next_step"]["old"], rows["next_step"]["new"]) == (None, "Send the offer")
    assert live.won not in json.dumps(card) and deal not in json.dumps(card)


async def test_the_card_of_a_task_names_the_project_and_the_whole_text(live):
    words = "Quote for the oven. " * 400
    title = f"Call {uuid.uuid4().hex}"
    r = await _ask(live, VIEWER, "todo", {"project_id": live.board, "title": title,
                                          "description": words})
    assert r.status_code == 202, r.text
    card = (await _request(live, VIEWER, r.json()["request_id"]))["card"]
    assert card["title"] == "Add a project task."
    assert card["change"]["notes"] == [core_write.NEW_TASK_LINE]
    assert card["class_line"] == "You can delete the task in Projects."
    place = card["change"]["place"]
    assert (place["label"], place["name"]) == ("Project", "Oven works board")
    assert place["path"] == [{"level": "space", "name": "Oven works"}] and "hidden" not in place
    facts = {f["label"]: f["value"] for f in place["facts"]}
    assert facts["Sharing"] == "Shared project"
    assert re.fullmatch(rf"\d{{4}}-\d\d-\d\d by {re.escape(OWNER)}", facts["Created"])
    assert {row["key"]: row["new"] for row in card["change"]["rows"]} == {
        "title": title, "description": words}
    assert live.board not in json.dumps(card) and _tasks(live, title) == 0


async def test_a_text_that_the_card_cannot_show_whole_opens_no_card(live):
    before = _open(live)
    r = await _ask(live, OWNER, "todo", {"project_id": live.board, "title": "Long",
                                         "description": "x" * 40000})
    assert (r.status_code, r.json()["detail"]["code"]) == (413, "payload_too_large")
    r = await _ask(live, OWNER, "todo", {"project_id": live.board, "title": "Call\u202e now"})
    assert r.status_code == 422
    assert _open(live) == before


async def test_a_stage_that_does_not_exist_opens_no_card(live, deal):
    r = await _ask(live, OWNER, "refresh", {"record_id": deal, "status_id": str(uuid.uuid4())})
    assert (r.status_code, r.json()["detail"]["field"]) == (422, "status_id")


async def _card(live, who, action, args) -> dict[str, Any]:
    r = await _ask(live, who, action, args)
    assert r.status_code == 202, r.text
    return (await _request(live, who, r.json()["request_id"]))["card"]


async def test_two_projects_of_one_name_give_two_cards(live):
    """P2-1. An app owner can make a double of a known project."""
    s = live.s
    double = _project(s, "Kitchen team", VIEWER)
    with live.admin.begin() as c:
        c.execute(text("UPDATE pm_projects SET name = 'Oven works board', created_by = :e,"
                       " lead = :e WHERE id = CAST(:i AS uuid)"), {"e": VIEWER, "i": double})
    places = [(await _card(live, VIEWER, "todo", {"project_id": p, "title": "Call"}))
              ["change"]["place"] for p in (live.board, double)]
    assert places[0]["name"] == places[1]["name"]
    assert places[1]["path"] == [{"level": "space", "name": "Kitchen team"}]
    assert places[0]["path"] != places[1]["path"] and places[0]["facts"] != places[1]["facts"]
    assert {"label": "Lead", "value": VIEWER} in places[1]["facts"]


async def test_a_parent_that_the_member_cannot_see_is_said_and_never_named(live):
    top = str(live.s.one("SELECT parent_project_id FROM pm_projects WHERE id = CAST(:i AS uuid)",
                         i=live.secret_board))
    shared = str(live.s.one(
        "INSERT INTO pm_projects (organization_id, name, created_by, parent_project_id)"
        " VALUES (CAST(:o AS uuid), 'Open board', :e, CAST(:p AS uuid)) RETURNING id",
        o=live.a, e=OWNER, p=top))
    live.s.one("INSERT INTO pm_project_grants (organization_id, project_id, subject, created_by)"
               " VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :s, :e) RETURNING project_id",
               o=live.a, p=shared, s=VIEWER, e=OWNER)
    card = await _card(live, VIEWER, "todo", {"project_id": shared, "title": "Call"})
    assert card["change"]["place"]["hidden"] is True and "path" not in card["change"]["place"]
    assert "Owner only" not in json.dumps(card)


async def test_a_personal_project_says_so(live):
    root = str(live.s.one(
        "INSERT INTO pm_projects (organization_id, name, created_by, personal_owner,"
        " owns_statuses) VALUES (CAST(:o AS uuid), 'My work', :e, :e, true) RETURNING id",
        o=live.a, e=VIEWER))
    live.s.one("INSERT INTO pm_project_grants (organization_id, project_id, subject, created_by)"
               " VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :e, :e) RETURNING project_id",
               o=live.a, p=root, e=VIEWER)
    card = await _card(live, VIEWER, "todo", {"project_id": root, "title": "Call"})
    assert {"label": "Sharing", "value": "Personal project"} in \
        card["change"]["place"]["facts"]


async def test_a_place_that_takes_no_task_opens_no_card(live):
    """P2-3. An archived project, a folder and a space."""
    s, before = live.s, _open(live)
    space = str(s.one("SELECT parent_project_id FROM pm_projects WHERE id = CAST(:i AS uuid)",
                      i=live.board))
    folder, old = (str(s.one(
        "INSERT INTO pm_projects (organization_id, name, created_by, parent_project_id, kind,"
        " archived_at) VALUES (CAST(:o AS uuid), :n, :e, CAST(:p AS uuid), :k,"
        " CASE WHEN :a THEN now() END) RETURNING id",
        o=s.org, n=n, e=OWNER, p=space, k=k, a=a)) for n, k, a in (
            ("Old files", "folder", False), ("Old board", "project", True)))
    for pid, status, code in ((space, 422, "project_holds_no_tasks"),
                              (folder, 422, "project_holds_no_tasks"),
                              (old, 409, "project_archived")):
        r = await _ask(live, OWNER, "todo", {"project_id": pid, "title": "Call"})
        assert (r.status_code, r.json()["detail"]["code"]) == (status, code), r.text
    assert _open(live) == before


async def test_a_move_that_closes_the_deal_never_says_that_it_can_be_undone(live, deal):
    """P2-2. The card says what the CRM then does, and the CRM does it."""
    args = {"record_id": deal, "status_id": live.signed, "amount": 15000}
    card = await _card(live, OWNER, "refresh", args)
    assert card["class_line"] == "This closes the deal and can start automations."
    assert "undo" not in json.dumps(card).lower()
    assert card["change"]["notes"] == [core_write.PROBABILITY_LINE]
    r = await _spend(live, OWNER, "refresh", await _approved(live, OWNER, "refresh", args))
    assert r.status_code == 200, r.text
    row = _row(live, "crm_deals", deal)
    assert row["closed_at"] is not None and row["probability"] == 50


async def test_a_move_that_does_nothing_by_itself_has_no_note(live, deal):
    card = await _card(live, OWNER, "refresh", {"record_id": deal, "status_id": live.new})
    assert "notes" not in card["change"]
    assert card["class_line"] == "You can undo this in the CRM."
    card = await _card(live, OWNER, "refresh",
                       {"record_id": deal, "status_id": live.won, "probability": 70})
    assert card["change"]["notes"] == [core_write.MOVES_LINE]


async def test_slow_reads_open_no_card_and_answer_503(live, monkeypatch):
    before = _open(live)
    monkeypatch.setattr(core_write, "PREPARE_S", 0.0)
    r = await _ask(live, OWNER, "todo", {"project_id": live.board, "title": "Call"})
    assert (r.status_code, r.json()["detail"]["code"]) == (503, "app_unavailable")
    assert _open(live) == before


async def test_a_lost_stage_with_no_reason_opens_no_card(live, deal):
    r = await _ask(live, OWNER, "refresh", {"record_id": deal, "status_id": live.dead})
    assert (r.status_code, r.json()["detail"]["field"]) == (422, "lost_reason_id")


async def test_a_stage_of_another_pipeline_opens_no_card(live, deal):
    s = live.s
    line = str(s.one("INSERT INTO crm_pipelines (organization_id, name, position) VALUES"
                     " (CAST(:o AS uuid), 'Ovens only', 50) RETURNING id", o=s.org))
    with live.admin.begin() as c:
        c.execute(text("UPDATE crm_deals SET pipeline_id = CAST(:p AS uuid)"
                       " WHERE id = CAST(:d AS uuid)"), {"p": line, "d": deal})
    args = {"record_id": deal, "status_id": live.won}
    # A pipeline that lists no stage takes any of them.
    assert (await _ask(live, OWNER, "refresh", args)).status_code == 202
    for stage in (live.new, live.signed):
        s.one("INSERT INTO crm_pipeline_stages (organization_id, pipeline_id, status_id, position)"
              " VALUES (CAST(:o AS uuid), CAST(:p AS uuid), CAST(:s AS uuid), 1)"
              " RETURNING pipeline_id", o=s.org, p=line, s=stage)
    before = _open(live)
    r = await _ask(live, OWNER, "refresh", {**args, "amount": 1})
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "stage_not_in_pipeline"), r.text
    assert _open(live) == before
    r = await _ask(live, OWNER, "refresh", {**args, "status_id": live.signed})
    assert r.status_code == 202, r.text


async def test_the_card_shows_both_currencies_when_the_currency_changes(live, deal):
    card = await _card(live, OWNER, "refresh",
                       {"record_id": deal, "amount": 100, "currency": "USD"})
    row = next(r for r in card["change"]["rows"] if r["key"] == "amount")
    assert (row["old_unit"], row["unit"]) == ("INR", "USD")


async def test_half_of_a_surrogate_pair_is_a_422_and_opens_no_card(live):
    """P3-3. The object write has its test in ``test_studio_action_door_r8.py``."""
    before = _open(live)
    # Raw JSON, because a client cannot write the character in UTF-8.
    r = await _raw_ask(live, OWNER, "todo", json.dumps(
        {"project_id": live.board, "title": "a\ud800"}).encode())
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "bad_args"), r.text
    r = await _raw_ask(live, OWNER, "todo", json.dumps(
        {"project_id": live.board, "title": "a", "\ud800": 1}).encode())
    assert r.status_code == 422
    assert _open(live) == before


async def test_the_same_ask_two_times_gives_one_card(live, deal):
    args = {"record_id": deal, "amount": 13000}
    first, again = [(await _ask(live, OWNER, "refresh", args)).json() for _ in range(2)]
    assert first["request_id"] == again["request_id"]


def _rename(live, project: str, name: str) -> None:
    with live.admin.begin() as c:
        c.execute(text("UPDATE pm_projects SET name = :n WHERE id = CAST(:i AS uuid)"),
                  {"n": name, "i": project})


async def test_a_second_ask_after_the_project_moved_gives_a_new_card(live):
    """Review P2: the open card shows the old place. Mutation: drop the stamp of the task -> red."""
    board = _project(live.s, "Moving team", OWNER)
    args = {"project_id": board, "title": "Call"}
    first = (await _ask(live, OWNER, "todo", args)).json()["request_id"]
    assert (await _ask(live, OWNER, "todo", args)).json()["request_id"] == first
    _rename(live, board, "Other board")
    second = (await _ask(live, OWNER, "todo", args)).json()["request_id"]
    assert second != first
    assert (await _request(live, OWNER, second))["card"]["change"]["place"]["name"] == "Other board"


# ── The spend ──────────────────────────────────────────────────────────────


async def test_a_project_that_moved_after_the_card_takes_no_task(live):
    """Review P2: the member approved the old place. Mutation: skip ``_place_refusal`` -> red."""
    board = _project(live.s, "Parent team", OWNER)
    title = f"Moved {uuid.uuid4().hex}"
    rid = await _approved(live, OWNER, "todo", {"project_id": board, "title": title})
    top = str(live.s.one("SELECT parent_project_id FROM pm_projects WHERE id = CAST(:i AS uuid)",
                         i=board))
    _rename(live, top, "Another parent")
    r = await _spend(live, OWNER, "todo", rid)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "request_mismatch"), r.text
    assert _tasks(live, title) == 0
    # The approval is not spent, so the state never says that something was saved.
    assert (await _request(live, OWNER, rid))["state"] == "approved"


async def test_a_task_that_was_made_stays_spent_when_the_project_moves(live):
    """A lost answer must not read as a stale card, or the member makes a second task."""
    board = _project(live.s, "Done team", OWNER)
    title = f"Done {uuid.uuid4().hex}"
    rid = await _approved(live, OWNER, "todo", {"project_id": board, "title": title})
    assert (await _spend(live, OWNER, "todo", rid)).status_code == 200
    _rename(live, board, "Moved later")
    r = await _spend(live, OWNER, "todo", rid)
    assert r.json()["detail"]["code"] == "request_spent"
    assert _tasks(live, title) == 1


async def test_the_second_read_of_the_place_holds_no_writer_slot(live, monkeypatch):
    """Review P2: a slow Projects must not stop the saves of other apps."""
    held: list[int] = []
    real = core_write.place_moved

    async def spy(*args):
        held.append(sum(invoke._IN_FLIGHT.values()))
        return await real(*args)

    monkeypatch.setattr(core_write, "place_moved", spy)
    title = f"Slot {uuid.uuid4().hex}"
    rid = await _approved(live, OWNER, "todo", {"project_id": live.board, "title": title})
    assert (await _spend(live, OWNER, "todo", rid)).status_code == 200
    assert held == [0]


async def test_a_rate_limit_at_the_second_read_spends_nothing(live, monkeypatch):
    """Verifier note: a 429 of the read says nothing about the write."""
    title = f"Limit {uuid.uuid4().hex}"
    rid = await _approved(live, OWNER, "todo", {"project_id": live.board, "title": title})

    async def limited(*_):
        raise HTTPException(status_code=429, detail="Slow down.")

    with monkeypatch.context() as m:
        m.setattr(core_write, "prepare", limited)
        r = await _spend(live, OWNER, "todo", rid)
        assert (r.status_code, r.json()["detail"]["code"]) == (503, "app_unavailable")
    assert _tasks(live, title) == 0
    assert (await _request(live, OWNER, rid))["state"] == "approved"


async def test_no_answer_to_the_second_read_of_the_place_spends_nothing(live, monkeypatch):
    title = f"Slow {uuid.uuid4().hex}"
    rid = await _approved(live, OWNER, "todo", {"project_id": live.board, "title": title})
    with monkeypatch.context() as m:
        m.setattr(core_write, "PREPARE_S", 0.0)
        r = await _spend(live, OWNER, "todo", rid)
        assert (r.status_code, r.json()["detail"]["code"]) == (503, "app_unavailable")
    assert _tasks(live, title) == 0
    assert (await _spend(live, OWNER, "todo", rid)).status_code == 200
    assert _tasks(live, title) == 1


@pytest.mark.parametrize("who", [OWNER, VIEWER])
async def test_a_member_with_the_crm_right_moves_the_deal_after_the_card(live, deal, who):
    """The owner and a viewer (owner answer of 2026-12-23, task 6612)."""
    rid = await _approved(live, who, "refresh", {"record_id": deal, "status_id": live.won})
    assert str(_row(live, "crm_deals", deal)["status_id"]) == live.new, "Approve runs nothing"
    r = await _spend(live, who, "refresh", rid)
    assert r.status_code == 200, r.text
    # The id and the stamp, and no other value of the deal.
    assert set(r.json()) == {"result"} and set(r.json()["result"]) == {"id", "updated_at"}
    assert r.json()["result"]["id"] == deal
    assert str(_row(live, "crm_deals", deal)["status_id"]) == live.won
    # The history of the CRM names the member who approved.
    assert _count(live, "SELECT count(*) FROM crm_status_changes WHERE entity_id ="
                  " CAST(:d AS uuid) AND changed_by = :w", d=deal, w=who) == 1
    assert (await _request(live, who, rid))["state"] == "done"


async def test_a_viewer_adds_a_task_as_the_viewer(live):
    title = f"Call {uuid.uuid4().hex}"
    rid = await _approved(live, VIEWER, "todo", {"project_id": live.board, "title": title})
    r = await _spend(live, VIEWER, "todo", rid)
    assert r.status_code == 200, r.text
    row = _row(live, "pm_tasks", r.json()["result"]["id"])
    assert (row["title"], row["created_by"], str(row["project_id"])) == (title, VIEWER, live.board)


async def test_one_approval_writes_one_time(live):
    title = f"Once {uuid.uuid4().hex}"
    rid = await _approved(live, OWNER, "todo", {"project_id": live.board, "title": title})
    got = [await _spend(live, OWNER, "todo", rid) for _ in range(3)]
    assert [r.status_code for r in got] == [200, 409, 409]
    assert got[1].json()["detail"]["code"] == "request_spent"
    assert _tasks(live, title) == 1


async def test_two_spends_that_race_write_one_time(live):
    title = f"Race {uuid.uuid4().hex}"
    rid = await _approved(live, OWNER, "todo", {"project_id": live.board, "title": title})
    from gateway.main import app as gateway_app

    async def both():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            async def one():
                return await client.post(
                    _path(live.pkg, "todo", f"?request_id={rid}"), json={},
                    headers={"Authorization": f"Bearer {INTERNAL}", "X-User-Email": OWNER})
            return await asyncio.gather(one(), one())

    got = await _in_scope(live, both)
    assert sorted(r.status_code for r in got) == [200, 409], [r.text for r in got]
    assert _tasks(live, title) == 1


async def test_the_body_of_a_resend_changes_nothing(live, deal):
    rid = await _approved(live, OWNER, "refresh", {"record_id": deal, "amount": 13000})
    r = await _spend(live, OWNER, "refresh", rid, {"record_id": deal, "amount": 1})
    assert r.status_code == 200, r.text
    assert float(_row(live, "crm_deals", deal)["amount"]) == 13000


async def test_a_spend_takes_no_step_of_an_object_write_or_of_a_render(live, deal, monkeypatch):
    """BRAIN-3 and BRAIN-F1: the stamps of a render and of a file write are read by their own
    steps only. Mutation: read ``_stamps`` in ``_spend_core_call`` -> red."""
    used: list[str] = []
    for name in ("_stamps", "_record_unmoved", "_moved_since_ask", "_run_spend", "_run_render",
                 "_render_read", "_open_or_find", "_close_render"):
        monkeypatch.setattr(invoke, name, lambda *a, _n=name, **k: used.append(_n))
    rid = await _approved(live, OWNER, "refresh", {"record_id": deal, "amount": 13500})
    # The stamp is the plain one of the CRM, with no version of the app.
    held = (await _request(live, OWNER, rid))["call"]["if_match"]
    assert held and " " not in held and "=" not in held
    r = await _spend(live, OWNER, "refresh", rid)
    assert r.status_code == 200, r.text
    assert used == [] and float(_row(live, "crm_deals", deal)["amount"]) == 13500


async def test_an_approval_binds_the_action_the_app_and_the_member(live, deal):
    rid = await _approved(live, OWNER, "refresh", {"record_id": deal, "amount": 14000})
    # `keep` is an object write, as the resend of a record tool of Mira names one.
    for r in (await _spend(live, OWNER, "todo", rid), await _spend(live, OWNER, "keep", rid),
              await _spend(live, OWNER, "refresh", rid, pid=live.pkg_alone),
              await _spend(live, VIEWER, "refresh", rid)):
        assert r.status_code in (404, 409), r.text
    assert float(_row(live, "crm_deals", deal)["amount"]) == 12000
    assert (await _request(live, OWNER, rid))["state"] == "approved"


@pytest.mark.parametrize("decision", [None, "decline"])
async def test_no_approval_writes_nothing(live, deal, decision):
    r = await _ask(live, OWNER, "refresh", {"record_id": deal, "amount": 16000})
    rid = r.json()["request_id"]
    if decision:
        await _decide(live, OWNER, rid, decision)
    r = await _spend(live, OWNER, "refresh", rid)
    assert r.status_code in (403, 409), r.text
    assert float(_row(live, "crm_deals", deal)["amount"]) == 12000


# ── A refusal is never a success ───────────────────────────────────────────


async def test_a_deal_that_moved_after_the_card_is_412_and_refused(live, deal):
    rid = await _approved(live, OWNER, "refresh", {"record_id": deal, "amount": 17000})
    moved = await _send(live, VIEWER, "PATCH", f"/crm/deals/{deal}", {"next_step": "Hidden words"})
    assert moved.status_code == 200, moved.text
    r = await _spend(live, OWNER, "refresh", rid)
    assert (r.status_code, r.json()["detail"]["code"]) == (412, "record_changed")
    assert "Hidden words" not in r.text and "current" not in r.text
    assert float(_row(live, "crm_deals", deal)["amount"]) == 12000
    assert (await _request(live, OWNER, rid))["state"] == "refused"
    again = await _spend(live, OWNER, "refresh", rid)
    assert (again.status_code, again.json()["detail"]["code"]) == (409, "request_closed")


async def test_a_mirror_crm_refuses_with_its_own_409(live, deal):
    sql = ("UPDATE crm_settings SET mode = :m WHERE organization_id = CAST(:o AS uuid)"
           " RETURNING organization_id")
    live.s.one("UPDATE crm_deals SET ext_source = 'zoho', ext_id = :x WHERE id = CAST(:d AS uuid)"
               " RETURNING id", d=deal, x=uuid.uuid4().hex)
    live.s.one(sql, m="mirror", o=live.a)
    try:
        rid = await _approved(live, OWNER, "refresh", {"record_id": deal, "amount": 18000})
        r = await _spend(live, OWNER, "refresh", rid)
        direct = await _send(live, OWNER, "PATCH", f"/crm/deals/{deal}", {"amount": 18000})
    finally:
        live.s.one(sql, m="native", o=live.a)
    assert direct.status_code == 409
    assert (r.status_code, r.json()["detail"]["code"], r.json()["detail"]["message"]) == (
        409, direct.json()["detail"]["code"], direct.json()["detail"]["message"])
    assert float(_row(live, "crm_deals", deal)["amount"]) == 12000
    assert (await _request(live, OWNER, rid))["state"] == "refused"


async def test_a_crm_right_that_goes_after_approve_stops_the_write(live, deal):
    rid = await _approved(live, VIEWER, "refresh", {"record_id": deal, "amount": 19000})
    sql = ("UPDATE crm_settings SET access = :x WHERE organization_id = CAST(:o AS uuid)"
           " RETURNING organization_id")
    live.s.one(sql, x="admins", o=live.a)
    try:
        r = await _spend(live, VIEWER, "refresh", rid)
    finally:
        live.s.one(sql, x="everyone", o=live.a)
    assert r.status_code == 403 and "access to the CRM" in r.text
    assert float(_row(live, "crm_deals", deal)["amount"]) == 12000
    assert (await _request(live, VIEWER, rid))["state"] == "refused"


@pytest.mark.parametrize("fault", ["timeout", "after_the_write", "server_error"])
async def test_no_answer_is_unknown_and_nothing_sends_it_again(live, monkeypatch, fault):
    title = f"Fault {uuid.uuid4().hex}"
    rid = await _approved(live, OWNER, "todo", {"project_id": live.board, "title": title})
    real, sent = door_op._send, []

    async def _broken(app, call, headers):
        if call.method == "GET":
            return await real(app, call, headers)
        sent.append(call.path)
        if fault == "timeout":
            await asyncio.sleep(5)
        if fault == "after_the_write":
            await real(app, call, headers)
            raise RuntimeError("the answer was lost")
        return httpx.Response(500, json={"id": "x"})

    monkeypatch.setattr(door_op, "_send", _broken)
    if fault == "timeout":
        monkeypatch.setattr(door_op, "TIMEOUT_S", 0.2)
    first = await _spend(live, OWNER, "todo", rid)
    again = await _spend(live, OWNER, "todo", rid)
    for r in (first, again):
        assert (r.status_code, r.json()["detail"]["code"]) == (409, "result_unknown"), r.text
        assert UNKNOWN_WORDS in r.json()["detail"]["message"]
    assert sent == ["/projects/tasks"], "the write left one time"
    assert _tasks(live, title) == (1 if fault == "after_the_write" else 0)
    assert (await _request(live, OWNER, rid))["state"] == "unknown"


async def test_a_crash_between_the_spend_and_the_answer_is_unknown(live, monkeypatch):
    from gateway.routes.studio import core_write

    title = f"Crash {uuid.uuid4().hex}"
    rid = await _approved(live, OWNER, "todo", {"project_id": live.board, "title": title})

    async def _dies(_request, _call):
        raise RuntimeError("the gateway stopped")

    with monkeypatch.context() as mp:
        mp.setattr(core_write, "send", _dies)
        with pytest.raises(RuntimeError):
            await _spend(live, OWNER, "todo", rid)
    assert (await _request(live, OWNER, rid))["state"] == "unknown"
    assert (await _spend(live, OWNER, "todo", rid)).json()["detail"]["code"] == "result_unknown"
    assert _tasks(live, title) == 0


async def test_no_session_is_open_while_the_app_runs_the_write(live, deal, monkeypatch):
    rid = await _approved(live, OWNER, "refresh", {"record_id": deal, "amount": 20000})
    real, seen = door_op._send, []

    async def _look(app, call, headers):
        seen.append((call.method, _count(
            live, "SELECT count(*) FROM pg_stat_activity WHERE usename = :r"
            " AND datname = current_database()"
            " AND state LIKE 'idle in transaction%'", r=_ROLE)))
        return await real(app, call, headers)

    monkeypatch.setattr(door_op, "_send", _look)
    assert (await _spend(live, OWNER, "refresh", rid)).status_code == 200
    assert (await _ask(live, OWNER, "refresh", {"record_id": deal, "amount": 1})).status_code == 202
    assert seen == [("PATCH", 0), ("GET", 0)]


# ── Who may ask ────────────────────────────────────────────────────────────


async def test_a_viewer_with_no_crm_right_gets_the_refusal_and_no_card(live, deal):
    before = _open(live)
    direct = await _send(live, NOCRM, "GET", f"/crm/deals/{deal}")
    r = await _ask(live, NOCRM, "refresh", {"record_id": deal, "amount": 1})
    assert direct.status_code == 403
    assert (r.status_code, r.json()["detail"]["message"]) == (403, direct.json()["detail"])
    assert _open(live) == before and "Oven" not in r.text


async def test_a_viewer_adds_no_task_to_a_project_that_the_viewer_cannot_see(live):
    before = _open(live)
    r = await _ask(live, VIEWER, "todo", {"project_id": live.secret_board, "title": "Copy"})
    assert r.status_code == 404 and "Owner only" not in r.text
    assert _open(live) == before


async def test_a_member_with_no_install_gets_the_404(live, deal):
    for query in ("?ask=1", f"?request_id={uuid.uuid4()}"):
        r = await _send(live, VIEWER, "POST", _path(live.pkg_alone, "refresh", query),
                        {"record_id": deal, "amount": 1})
        assert r.status_code == 404, r.text


async def test_another_org_gets_the_404(live, deal):
    r = await _ask(live, STRANGER, "refresh", {"record_id": deal, "amount": 1})
    assert r.status_code == 404
    r = await _ask(live, STRANGER, "refresh", {"record_id": deal, "amount": 1}, pid=live.pkg_b)
    assert r.status_code == 404 and "Oven" not in r.text
    r = await _ask(live, STRANGER, "todo", {"project_id": live.board, "title": "x"}, pid=live.pkg_b)
    assert r.status_code == 404 and "works" not in r.text


async def test_the_app_still_saves_no_record_of_its_own_for_a_viewer(live):
    r = await _ask(live, VIEWER, "keep", {"data": {"text": "a copy"}})
    assert (r.status_code, r.json()["detail"]["code"]) == (403, "read_only")


# ── The calls that write nothing ───────────────────────────────────────────


async def _signed(live, who, action, args, query="") -> httpx.Response:
    """A direct call, with the proof that the BFF signs."""
    from gateway.main import app as gateway_app

    where = _path(live.pkg, action)

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.post(where + query, json=args, headers={
                "Authorization": f"Bearer {INTERNAL}", "X-User-Email": who,
                direct_proof.HEADER: direct_proof.sign(PROOF_KEY, who, "POST", where)})
    return await _in_scope(live, go)


@pytest.mark.parametrize("who", [OWNER, VIEWER])
async def test_a_direct_call_a_click_and_a_bare_call_write_nothing(live, deal, who):
    args = {"record_id": deal, "amount": 1}
    before = _open(live)
    for r in (await _signed(live, who, "refresh", args),
              await _signed(live, who, "refresh", args, f"?click={uuid.uuid4()}"),
              await _signed(live, who, "refresh", args, "?ask=1"),
              await _send(live, who, "POST", _path(live.pkg, "refresh"), args)):
        assert (r.status_code, r.json()["detail"]["code"]) == (403, "approval_required"), r.text
    assert float(_row(live, "crm_deals", deal)["amount"]) == 12000 and _open(live) == before


async def test_a_preview_writes_nothing_and_opens_no_card(live, deal, monkeypatch):
    before, sent = _open(live), []
    monkeypatch.setattr(door_op, "_send", lambda *a: sent.append(a))
    for query in ("?preview=1", "?preview=1&ask=1"):
        r = await _signed(live, OWNER, "refresh", {"record_id": deal, "amount": 1}, query)
        assert r.status_code == 200 and r.json()["preview"] is True, r.text
        r = await _signed(live, VIEWER, "refresh", {"record_id": deal, "amount": 1}, query)
        assert (r.status_code, r.json()["detail"]["code"]) == (403, "read_only")
    assert sent == [] and _open(live) == before


async def test_a_run_with_no_person_asks_and_writes_nothing(live, deal):
    rid = await _approved(live, OWNER, "refresh", {"record_id": deal, "amount": 1})
    before = _open(live)
    with no_person_scope():
        for r in (await _ask(live, OWNER, "refresh", {"record_id": deal, "amount": 2}),
                  await _spend(live, OWNER, "refresh", rid)):
            assert (r.status_code, r.json()["detail"]["code"]) == (403, "no_person_present")
    assert float(_row(live, "crm_deals", deal)["amount"]) == 12000 and _open(live) == before


async def test_an_outside_agent_asks_and_writes_nothing(live, deal):
    from gateway.main import app as gateway_app

    rid = await _approved(live, OWNER, "refresh", {"record_id": deal, "amount": 1})
    before = _open(live)

    async def _agent(request: Request):
        found = await get_current_user(
            request.headers.get("x-user-email"), None, request.headers.get("authorization"),
            request)
        return dataclasses.replace(found, agent=AgentScope(connection_id=str(uuid.uuid4())))

    gateway_app.dependency_overrides[get_current_user] = _agent
    try:
        for r in (await _ask(live, OWNER, "refresh", {"record_id": deal, "amount": 2}),
                  await _spend(live, OWNER, "refresh", rid)):
            assert (r.status_code, r.json()["detail"]["code"]) == (403, "outside_agent"), r.text
    finally:
        gateway_app.dependency_overrides.pop(get_current_user)
    assert float(_row(live, "crm_deals", deal)["amount"]) == 12000 and _open(live) == before


async def test_a_workflow_node_cannot_name_a_core_write(live, deal):
    from gateway.routes.studio import invoke

    async def go():
        async with tenant_session(live.a) as db:
            return await invoke.plan_workflow_write(
                db, member=OWNER, package_id=live.pkg, action="refresh", record_id=deal,
                data={"amount": 1})
    assert await _in_scope(live, go) is None
    assert float(_row(live, "crm_deals", deal)["amount"]) == 12000


# ── The flag and the versions ──────────────────────────────────────────────


@pytest.mark.parametrize("flag", ["studio_core_writes_orgs", "studio_core_reads_orgs",
                                  "studio_door_ops_orgs", "app_requests_orgs"])
async def test_with_a_flag_off_the_door_answers_as_before(live, deal, monkeypatch, flag):
    rid = await _approved(live, OWNER, "refresh", {"record_id": deal, "amount": 1})
    monkeypatch.setattr(get_settings(), flag, "")
    for r in (await _ask(live, OWNER, "refresh", {"record_id": deal, "amount": 1}),
              await _spend(live, OWNER, "refresh", rid)):
        assert (r.status_code, r.json()["detail"]["code"]) == (403, "not_in_catalog"), r.text
    assert float(_row(live, "crm_deals", deal)["amount"]) == 12000


async def test_a_version_that_drops_the_action_stops_the_spend(live):
    """The last test of the owner app that has no install."""
    title = f"Drop {uuid.uuid4().hex}"
    r = await _ask(live, OWNER, "todo", {"project_id": live.board, "title": title},
                   pid=live.pkg_alone)
    rid = r.json()["request_id"]
    await _decide(live, OWNER, rid)

    async def publish(actions):
        async def go():
            async with tenant_session(live.a) as db:
                await db.execute(text("UPDATE apps SET manifest = CAST(:m AS jsonb)"
                                      " WHERE id = CAST(:p AS uuid)"),
                                 {"m": json.dumps({**MANIFEST, "actions": actions}),
                                  "p": live.pkg_alone})
                await go_live(db, OWNER, live.pkg_alone)
        await _in_scope(live, go)

    await publish([a for a in MANIFEST["actions"] if a["id"] != "todo"])
    r = await _spend(live, OWNER, "todo", rid, pid=live.pkg_alone)
    assert (r.status_code, r.json()["detail"]["code"]) == (403, "not_declared"), r.text
    # The same id now names another write: the approval does not fit it.
    await publish([{"id": "todo", "uses": "crm.update_deal"}])
    r = await _spend(live, OWNER, "todo", rid, pid=live.pkg_alone)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "request_mismatch"), r.text
    assert _tasks(live, title) == 0


# ── The audit ──────────────────────────────────────────────────────────────


async def test_the_audit_rows_hold_the_op_and_the_request_and_no_value(live, deal):
    before = len(_audits(live, live.pkg))
    rid = await _approved(live, VIEWER, "refresh", {
        "record_id": deal, "amount": 21000, "next_step": "Private words"})
    assert (await _spend(live, VIEWER, "refresh", rid)).status_code == 200
    rows = _audits(live, live.pkg)[before:]
    assert [d["outcome"] for _, _, d in rows] == ["asked", "sent", "ran"]
    for org, email, detail in rows:
        assert (org, email) == (live.a, VIEWER)
        assert (detail["uses"], detail["class"], detail["request_id"]) == (
            "crm.update_deal", "B", rid)
        assert detail["viewer"] is True
        for secret in ("Private words", "21000", "Oven"):
            assert secret not in json.dumps(detail)
