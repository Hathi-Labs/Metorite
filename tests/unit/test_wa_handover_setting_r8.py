"""WS-WB WB-5a — the hand-over setting, the columns and the intake source (R8).

Spec: ``project-docs/specs/whatsapp_bots.md`` §14.3 (WB-5a). Task 2656.

This suite runs the REAL routes ``GET`` and ``PUT /whatsapp/org/handover``
and the REAL ``POST /projects/intake`` through their real routers, against
the phase-4 catalog of ``test_h3_rls_promotion_rehearsal``, as its
NOSUPERUSER NOBYPASSRLS role ``acb_app_h3rls``. It calls no outside service.

R7 fences named here:

* ``wa-handover-dark``: with ``WHATSAPP_BOTS_ORGS`` off for the org, each
  route answers 403 and writes nothing.
* ``wa-handover-rights``: each route needs ``feature:whatsapp`` and
  ``integrations:manage``.
* ``wa-handover-project``: the PUT refuses a project that the caller cannot
  open (another org, unknown, hidden, sealed or not a UUID) with the same 404.
  An id that Python takes and Postgres refuses also gives 404, and the stored
  id is always the canonical form. Only the PUT takes the share lock.
  It refuses a personal or archived project and a space with 422. It refuses
  a bad ``reply_text`` with 422. Each refusal writes nothing.
* ``wa-handover-audit``: each write leaves one audit event.
* ``wa-handover-tenant``: org B cannot read or write the setting of org A.
* ``wa-intake-source``: ``POST /projects/intake`` with the source
  ``whatsapp`` gets 422, as ``github`` does.
* ``wa-chat-task-same-org``: the migration's guard refuses a hand-over task
  of another org on ``wa_chats``, for the app role and for a superuser.

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=5 && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_wa_handover_setting_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

import httpx
from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.unit import _github_r8 as g
from tests.unit._agent_board_r8 import member, project

# ``promoted`` and ``app_engine`` are fixtures used by name, so the import is
# load-bearing even though ruff reads it as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
REAL_CLIENT = httpx.AsyncClient
DOMAIN = "wb5a-r8.test"
ADMIN_A, ADMIN_A2, ADMIN_B = (f"{n}@{DOMAIN}" for n in ("admin-a", "admin-a2", "admin-b"))
KEY = "whatsapp_handover"
PATH = "/whatsapp/org/handover"
ALL = ("feature:whatsapp", "integrations:manage")


def _migration() -> Path:
    """The WB-5a migration, found by CONTENT and never by number (R1)."""
    hits = [
        p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
        if "CREATE OR REPLACE FUNCTION wa_chats_same_org_task()"
        in p.read_text(encoding="utf-8")
    ]
    assert len(hits) == 1, f"expected one WB-5a migration, found {hits}"
    return hits[0]


# ── The world ───────────────────────────────────────────────────────────────


def _exec(p: Any, sql: str, **params: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(sql), params)


def _digits(n: int = 15) -> str:
    return str(uuid.uuid4().int)[:n]


def _chat(p: Any, org: str) -> str:
    """One org number of *org* and one chat on it, as the superuser."""
    with p.admin_engine.begin() as c:
        account = str(c.execute(text(
            "INSERT INTO wa_accounts (owner_kind, user_id, phone_number, "
            "phone_number_id, waba_id, credentials_encrypted, provider, "
            "sync_status, organization_id, waba_verified_at) VALUES ('org', NULL, "
            ":ph, :p, :w, 'enc', 'cloud_api', 'live', CAST(:o AS uuid), now()) "
            "RETURNING id"),
            {"ph": "+" + _digits(12), "p": _digits(), "w": _digits(),
             "o": org}).scalar_one())
        return str(c.execute(text(
            "INSERT INTO wa_chats (account_id, wa_chat_id, organization_id) "
            "VALUES (CAST(:a AS uuid), :w, CAST(:o AS uuid)) RETURNING id"),
            {"a": account, "w": _digits(12), "o": org}).scalar_one())


@pytest.fixture(scope="module")
def seeded(promoted):  # noqa: F811
    """Org A: a space with two projects, and a second space that only
    ADMIN_A2 opens. Org B: one space and one project. A task and a chat in
    each org."""
    p = promoted
    for email, org in ((ADMIN_A, p.org_a), (ADMIN_A2, p.org_a), (ADMIN_B, p.org_b)):
        member(p, org, email)

    class S:
        pass

    s = S()
    s.p = p
    s.space = project(p, p.org_a, ADMIN_A, grant=ADMIN_A)
    s.team = project(p, p.org_a, ADMIN_A, parent=s.space)
    s.queue = project(p, p.org_a, ADMIN_A, parent=s.space)
    s.hidden_space = project(p, p.org_a, ADMIN_A2, grant=ADMIN_A2)
    s.hidden = project(p, p.org_a, ADMIN_A2, parent=s.hidden_space)
    s.space_b = project(p, p.org_b, ADMIN_B, grant=ADMIN_B)
    s.team_b = project(p, p.org_b, ADMIN_B, parent=s.space_b)
    s.task_a = g.seed_task(p, p.org_a, ADMIN_A)
    s.task_b = g.seed_task(p, p.org_b, ADMIN_B)
    s.chat_a = _chat(p, p.org_a)
    s.chat_b = _chat(p, p.org_b)
    return s


@pytest.fixture
def world(seeded, monkeypatch):
    from gateway.routes import integrations

    p = seeded.p
    projects = [seeded.team["id"], seeded.queue["id"], seeded.hidden["id"],
                seeded.team_b["id"], seeded.space["id"]]

    def wipe() -> None:
        _exec(p, "DELETE FROM org_settings WHERE key = :k", k=KEY)
        _exec(p, "DELETE FROM pm_intake WHERE lower(source) IN ('whatsapp', 'github')")
        _exec(p, "UPDATE pm_projects SET archived_at = NULL, personal_owner = NULL, "
                 "sealed_at = NULL WHERE id = ANY(CAST(:ps AS uuid[]))", ps=projects)

    wipe()
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs",
                        f"{p.org_a},{p.org_b}", raising=False)

    class W:
        pass

    w = W()
    w.s, w.p = seeded, p
    w.audits = []
    monkeypatch.setattr(integrations, "audit_integration",
                        lambda user, org, target, **kw: w.audits.append((org, target, kw)))
    yield w
    wipe()


def _user(email: str, org: str, perms: tuple[str, ...] = ALL) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(perms)), organization_id=org)


def _route(w: Any, who: UserContext, method: str, body: Any = None, *,
           path: str = PATH, routers: list[Any] | None = None) -> httpx.Response:
    if routers is None:
        from gateway.routes.whatsapp import router

        routers = [router]
    return asyncio.run(g.call(w.p, who, routers, method, path,
                              real_client=REAL_CLIENT, body=body))


def _put(w: Any, body: Any, *, who: str = ADMIN_A, org: str | None = None,
         perms: tuple[str, ...] = ALL) -> httpx.Response:
    return _route(w, _user(who, org or w.p.org_a, perms), "PUT", body)


def _get(w: Any, *, who: str = ADMIN_A, org: str | None = None,
         perms: tuple[str, ...] = ALL) -> httpx.Response:
    return _route(w, _user(who, org or w.p.org_a, perms), "GET")


def _stored(w: Any, org: str) -> Any:
    with w.p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT value, updated_by FROM org_settings "
            "WHERE organization_id = CAST(:o AS uuid) AND key = :k"),
            {"o": org, "k": KEY}).first()
    return row


def _settings_count(w: Any) -> int:
    return int(g.scalar(w.p, "SELECT count(*) FROM org_settings WHERE key = :k", k=KEY))


def _assert_non_priv(app_eng) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], (
        "this suite connects as a SUPERUSER/BYPASSRLS role, so RLS is bypassed")


def test_the_app_role_really_cannot_bypass_rls(app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)


# ── The routes: the happy path ──────────────────────────────────────────────


def test_a_put_stores_the_setting_and_leaves_one_audit_event(world) -> None:
    w = world
    resp = _put(w, {"project_id": w.s.team["id"], "reply_text": "  An automatic reply.\nA person will answer.  "})
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"project_id": w.s.team["id"],
                           "reply_text": "An automatic reply.\nA person will answer.",
                           "configured": True}
    row = _stored(w, w.p.org_a)
    assert row.value == {"project_id": w.s.team["id"],
                         "reply_text": "An automatic reply.\nA person will answer."}
    assert row.updated_by == ADMIN_A
    assert [(a[0], a[1], a[2]["action"], a[2]["project_id"], a[2]["custom_reply"])
            for a in w.audits] == [
        (w.p.org_a, "whatsapp", "whatsapp.handover.set", w.s.team["id"], True)]

    got = _get(w)
    assert got.status_code == 200, got.text
    assert got.json() == resp.json()

    # A second write replaces the first, with no reply text, and one more event.
    again = _put(w, {"project_id": w.s.queue["id"]})
    assert again.status_code == 200, again.text
    assert _stored(w, w.p.org_a).value == {"project_id": w.s.queue["id"]}
    assert _get(w).json() == {"project_id": w.s.queue["id"], "reply_text": None,
                              "configured": True}
    assert len(w.audits) == 2 and _settings_count(w) == 1


def test_a_get_with_no_setting_reads_nothing(world) -> None:
    resp = _get(world)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"project_id": None, "reply_text": None, "configured": False}


def test_a_get_hides_a_project_that_the_caller_cannot_open(world) -> None:
    w = world
    _exec(w.p, "INSERT INTO org_settings (organization_id, key, value, updated_by) "
               "VALUES (CAST(:o AS uuid), :k, CAST(:v AS jsonb), 'x')",
          o=w.p.org_a, k=KEY, v=json.dumps({"project_id": w.s.hidden["id"]}))
    resp = _get(w)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"project_id": None, "reply_text": None, "configured": True}
    # ADMIN_A2 opens the hidden space, so the same setting shows the id.
    assert _get(w, who=ADMIN_A2).json()["project_id"] == w.s.hidden["id"]


# ── wa-handover-dark and wa-handover-rights ────────────────────────────────


def test_with_the_flag_off_each_route_answers_403_and_writes_nothing(
    world, monkeypatch,
) -> None:
    w = world
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", w.p.org_b, raising=False)
    put = _put(w, {"project_id": w.s.team["id"]})
    assert put.status_code == 403, put.text
    assert put.json()["detail"]["code"] == "whatsapp_bots_off"
    get = _get(w)
    assert get.status_code == 403, get.text
    assert _settings_count(w) == 0 and w.audits == []
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", "", raising=False)
    assert _get(w, who=ADMIN_B, org=w.p.org_b).status_code == 403


@pytest.mark.parametrize("perms", [("feature:whatsapp",), ("integrations:manage",)])
def test_each_route_needs_both_rights(world, perms) -> None:
    w = world
    assert _put(w, {"project_id": w.s.team["id"]}, perms=perms).status_code == 403
    assert _get(w, perms=perms).status_code == 403
    assert _settings_count(w) == 0 and w.audits == []


# ── wa-handover-project ─────────────────────────────────────────────────────


#: Ids that Python's ``uuid.UUID`` takes and Postgres refuses. Each one names
#: no project, so each gives 404 and never 500 (review of 0d7426263, F2).
_ODD_IDS = {
    "urn": "urn:uuid:9e1a2b3c-4d5e-4f60-8a7b-1c2d3e4f5a6b",
    "braced_odd": "{9e1a2b3c4d5-e4f60-8a7b1c2d3e4f5a6b}",
    "hyphen_odd": "9-e1a2b3c4d5e4f608a7b1c2d3e4f5a6b",
    "sign": "+e1a2b3c4d5e4f608a7b1c2d3e4f5a6b",
    "underscore": "9_1a2b3c4d5e4f608a7b1c2d3e4f5a6b",
}


@pytest.mark.parametrize("which", ["hidden", "team_b", "random", "bad", "sealed",
                                   *_ODD_IDS])
def test_a_project_the_caller_cannot_open_is_404(world, which) -> None:
    w = world
    if which == "sealed":
        _exec(w.p, "UPDATE pm_projects SET sealed_at = now() WHERE id = CAST(:i AS uuid)",
              i=w.s.team["id"])
    target = {"hidden": w.s.hidden["id"], "team_b": w.s.team_b["id"],
              "random": str(uuid.uuid4()), "bad": "not-a-uuid",
              "sealed": w.s.team["id"], **_ODD_IDS}[which]
    resp = _put(w, {"project_id": target})
    assert resp.status_code == 404, resp.text
    assert resp.json()["detail"] == "Project not found"
    assert _settings_count(w) == 0 and w.audits == []


@pytest.mark.parametrize("form", ["urn", "braced_upper", "hyphen_odd"])
def test_another_form_of_a_project_id_stores_the_canonical_id(world, form) -> None:
    """The PUT sends Postgres only the canonical id, and it stores that id."""
    w = world
    pid = w.s.team["id"]
    bare = pid.replace("-", "")
    sent = {"urn": f"urn:uuid:{pid}", "braced_upper": "{" + pid.upper() + "}",
            "hyphen_odd": f"{bare[0]}-{bare[1:]}"}[form]
    resp = _put(w, {"project_id": sent})
    assert resp.status_code == 200, resp.text
    assert resp.json()["project_id"] == pid
    assert _stored(w, w.p.org_a).value == {"project_id": pid}
    assert str(uuid.UUID(pid)) == pid
    assert _get(w).json()["project_id"] == pid


def test_only_the_put_takes_the_share_lock(world, monkeypatch) -> None:
    """The GET writes nothing, so it reads the project with no FOR SHARE
    (review of 0d7426263, F3)."""
    from gateway.routes.projects import core

    w = world
    real = core.load_visible_project
    locks: list[bool] = []

    async def spy(db, vis, project_id, *, lock_share=False):
        locks.append(lock_share)
        return await real(db, vis, project_id, lock_share=lock_share)

    monkeypatch.setattr(core, "load_visible_project", spy)
    assert _put(w, {"project_id": w.s.team["id"]}).status_code == 200
    assert locks == [True]
    assert _get(w).status_code == 200
    assert locks == [True, False]


@pytest.mark.parametrize("case", ["space", "archived", "personal"])
def test_a_project_that_takes_no_task_is_422(world, case) -> None:
    w = world
    target = w.s.team["id"]
    if case == "space":
        target = w.s.space["id"]
    else:
        sql = ("archived_at = now()" if case == "archived"
               else f"personal_owner = '{ADMIN_A}'")
        _exec(w.p, f"UPDATE pm_projects SET {sql} WHERE id = CAST(:i AS uuid)", i=target)
    resp = _put(w, {"project_id": target})
    assert resp.status_code == 422, resp.text
    code = {"space": "project_no_tasks", "archived": "project_archived",
            "personal": "project_personal"}[case]
    assert resp.json()["detail"]["code"] == code
    assert _settings_count(w) == 0 and w.audits == []


@pytest.mark.parametrize("reply", [
    "", "   \n ", "x" * 1001, "a\x00b", "a\tb", "a\rb", "a\x7fb", "a\x85b",
])
def test_a_bad_reply_text_is_422(world, reply) -> None:
    w = world
    resp = _put(w, {"project_id": w.s.team["id"], "reply_text": reply})
    assert resp.status_code == 422, resp.text
    assert _settings_count(w) == 0 and w.audits == []


def test_a_lone_surrogate_in_the_reply_is_422(world) -> None:
    """JSON can carry a lone surrogate as an escape, and Postgres refuses it. The
    test client cannot encode one, so this runs the pure check. The parametrized
    422 test above proves that the route calls it."""
    from gateway.routes.whatsapp import org_handover

    assert org_handover.reply_refusal("a\ud800b") is not None
    assert org_handover.reply_refusal("a\U0001f600b") is None


def test_a_reply_of_1000_characters_with_new_lines_is_kept(world) -> None:
    w = world
    reply = ("line\n" * 200)[:-1] + "!"
    assert len(reply) == 1000
    resp = _put(w, {"project_id": w.s.team["id"], "reply_text": reply})
    assert resp.status_code == 200, resp.text
    assert _stored(w, w.p.org_a).value["reply_text"] == reply


def test_the_body_names_no_org(world) -> None:
    w = world
    resp = _put(w, {"project_id": w.s.team["id"], "organization_id": w.p.org_b})
    assert resp.status_code == 422 and _settings_count(w) == 0


# ── wa-handover-tenant ──────────────────────────────────────────────────────


def test_org_b_cannot_read_or_write_the_setting_of_org_a(world) -> None:
    w = world
    assert _put(w, {"project_id": w.s.team["id"]}).status_code == 200

    # Org B reads its own empty setting, never the setting of org A.
    seen = _get(w, who=ADMIN_B, org=w.p.org_b)
    assert seen.status_code == 200, seen.text
    assert seen.json() == {"project_id": None, "reply_text": None, "configured": False}

    # Org B cannot point its setting at a project of org A.
    refused = _put(w, {"project_id": w.s.team["id"]}, who=ADMIN_B, org=w.p.org_b)
    assert refused.status_code == 404, refused.text
    assert _stored(w, w.p.org_b) is None

    # A write of org B to its own project leaves the setting of org A as it was.
    assert _put(w, {"project_id": w.s.team_b["id"]}, who=ADMIN_B,
                org=w.p.org_b).status_code == 200
    assert _stored(w, w.p.org_a).value == {"project_id": w.s.team["id"]}
    assert _stored(w, w.p.org_b).value == {"project_id": w.s.team_b["id"]}
    assert [a[0] for a in w.audits] == [w.p.org_a, w.p.org_b]


def test_the_read_seam_sees_only_the_bound_org(world, app_engine) -> None:  # noqa: F811
    """``load_setting`` in a session bound to org B reads no row of org A."""
    from acb_common.db import tenant_session
    from gateway.routes.whatsapp.org_handover import load_setting

    from tests.unit._tenant_ladder import tenant_engine_scope

    w = world
    _exec(w.p, "INSERT INTO org_settings (organization_id, key, value, updated_by) "
               "VALUES (CAST(:o AS uuid), :k, CAST(:v AS jsonb), 'x')",
          o=w.p.org_a, k=KEY, v=json.dumps({"project_id": w.s.team["id"]}))

    async def read(org: str) -> Any:
        async with tenant_engine_scope(g.app_dsn(w.p)), tenant_session(org) as db:
            return await load_setting(db)

    assert asyncio.run(read(w.p.org_a)) == {"project_id": w.s.team["id"],
                                            "reply_text": None}
    assert asyncio.run(read(w.p.org_b)) is None


# ── wa-intake-source ────────────────────────────────────────────────────────


@pytest.mark.parametrize("source", ["whatsapp", " WhatsApp ", "github"])
def test_a_request_cannot_send_a_server_source(world, source) -> None:
    from gateway.routes.projects import router

    w = world
    who = _user(ADMIN_A, w.p.org_a, ("feature:projects",))
    resp = _route(w, who, "POST", {"project_id": w.s.team["id"], "title": "x",
                                   "source": source},
                  path="/projects/intake", routers=[router])
    assert resp.status_code == 422, resp.text
    assert int(g.scalar(w.p, "SELECT count(*) FROM pm_intake WHERE lower(source) "
                             "IN ('whatsapp', 'github')")) == 0


def test_another_source_still_captures(world) -> None:
    from gateway.routes.projects import router

    w = world
    who = _user(ADMIN_A, w.p.org_a, ("feature:projects",))
    resp = _route(w, who, "POST", {"project_id": w.s.team["id"], "title": "x",
                                   "source": "email"},
                  path="/projects/intake", routers=[router])
    assert resp.status_code in (200, 201), resp.text
    _exec(w.p, "DELETE FROM pm_intake WHERE source = 'email'")


# ── The migration and wa-chat-task-same-org ─────────────────────────────────


def test_the_migration_is_one_expand_only_file() -> None:
    body = _migration().read_text(encoding="utf-8")
    assert "SET lock_timeout" in body
    for column in ("conversation_state", "handover_task_id", "state_version",
                   "conversation_state_at"):
        assert f"ADD COLUMN IF NOT EXISTS {column}" in body, column
    assert "NOT VALID" in body and "VALIDATE CONSTRAINT wa_chats_conversation_state" in body
    assert "ON DELETE SET NULL" in body
    assert "DROP " not in body.upper()


def test_the_migration_replays_and_changes_nothing(seeded) -> None:
    """A second and a third run of the file change no row and add nothing."""
    from tests.unit._tenant_ladder import _exec_file

    p = seeded.p
    count_sql = (
        "SELECT (SELECT count(*) FROM pg_constraint WHERE conname = "
        "'wa_chats_conversation_state'), (SELECT count(*) FROM pg_trigger WHERE "
        "tgname = 'trg_wa_chats_same_org_handover_task'), (SELECT count(*) FROM "
        "pg_constraint WHERE conrelid = 'wa_chats'::regclass AND contype = 'f' "
        "AND confrelid = 'pm_tasks'::regclass), (SELECT count(*) FROM pg_indexes "
        "WHERE indexname = 'wa_chats_handover_task_idx')")
    _exec(p, "UPDATE wa_chats SET state_version = 3, conversation_state = 'open' "
             "WHERE id = CAST(:i AS uuid)", i=seeded.chat_a)
    try:
        for _ in range(2):
            with p.admin_engine.begin() as c:
                _exec_file(c, str(_migration()))
        assert tuple(g.rows(p, count_sql)[0]) == (1, 1, 1, 1)
        row = g.rows(p, "SELECT state_version, conversation_state FROM wa_chats "
                        "WHERE id = CAST(:i AS uuid)", i=seeded.chat_a)[0]
        assert (row.state_version, row.conversation_state) == (3, "open")
    finally:
        _exec(p, "UPDATE wa_chats SET state_version = 0, conversation_state = NULL "
                 "WHERE id = CAST(:i AS uuid)", i=seeded.chat_a)


def test_the_columns_the_check_and_the_index(seeded) -> None:
    p = seeded.p
    with p.admin_engine.connect() as c:
        cols = {r[0]: (r[1], r[2], r[3]) for r in c.execute(text(
            "SELECT column_name, data_type, is_nullable, column_default "
            "FROM information_schema.columns WHERE table_name = 'wa_chats' "
            "AND column_name IN ('conversation_state', 'handover_task_id', "
            "'state_version', 'conversation_state_at')")).all()}
        index = c.execute(text(
            "SELECT indexdef FROM pg_indexes WHERE indexname = "
            "'wa_chats_handover_task_idx'")).scalar()
        fk = c.execute(text(
            "SELECT confdeltype FROM pg_constraint WHERE conrelid = 'wa_chats'::regclass "
            "AND contype = 'f' AND confrelid = 'pm_tasks'::regclass")).scalar()
        version = c.execute(text(
            "SELECT state_version FROM wa_chats WHERE id = CAST(:i AS uuid)"),
            {"i": seeded.chat_a}).scalar()
    assert cols["conversation_state"][:2] == ("text", "YES")
    assert cols["handover_task_id"][:2] == ("uuid", "YES")
    assert cols["state_version"][:2] == ("integer", "YES")
    assert cols["state_version"][2] == "0"
    assert cols["conversation_state_at"][:2] == ("timestamp with time zone", "YES")
    assert index is not None and "WHERE (handover_task_id IS NOT NULL)" in index
    assert fk == "n"  # ON DELETE SET NULL
    assert version == 0
    for state in ("pending", "open", "resolved", None):
        _exec(p, "UPDATE wa_chats SET conversation_state = :s WHERE id = CAST(:i AS uuid)",
              s=state, i=seeded.chat_a)
    with pytest.raises(DBAPIError) as err:
        _exec(p, "UPDATE wa_chats SET conversation_state = 'closed' "
                 "WHERE id = CAST(:i AS uuid)", i=seeded.chat_a)
    assert err.value.orig.sqlstate == "23514"


def _app_exec(p: Any, org: str, sql: str, **params: Any) -> None:
    eng = create_engine(p.app_url, future=True)
    try:
        with eng.connect() as c, c.begin():
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text(sql), params)
    finally:
        eng.dispose()


def _sqlstate(fn) -> str | None:
    try:
        fn()
    except DBAPIError as exc:
        return exc.orig.sqlstate
    return None


def test_a_chat_cannot_name_a_task_of_another_org(seeded) -> None:
    s = seeded
    p = s.p
    move = ("UPDATE wa_chats SET handover_task_id = CAST(:t AS uuid) "
            "WHERE id = CAST(:i AS uuid)")
    # The app role, bound to org A.
    assert _sqlstate(lambda: _app_exec(p, p.org_a, move, t=s.task_b, i=s.chat_a)) == "23503"
    # A superuser that reads each org gets the same refusal.
    assert _sqlstate(lambda: _exec(p, move, t=s.task_b, i=s.chat_a)) == "23503"
    # An INSERT of the app role bound to org A, too.
    account = g.scalar(p, "SELECT account_id::text FROM wa_chats WHERE id = CAST(:i AS uuid)",
                       i=s.chat_a)
    insert = ("INSERT INTO wa_chats (account_id, wa_chat_id, organization_id, "
              "handover_task_id) VALUES (CAST(:a AS uuid), :w, CAST(:o AS uuid), "
              "CAST(:t AS uuid))")
    assert _sqlstate(lambda: _app_exec(p, p.org_a, insert, a=account, w=_digits(12),
                                       o=p.org_a, t=s.task_b)) == "23503"
    # A task id that names no task.
    assert _sqlstate(lambda: _app_exec(p, p.org_a, move, t=str(uuid.uuid4()),
                                       i=s.chat_a)) == "23503"
    assert g.scalar(p, "SELECT handover_task_id FROM wa_chats WHERE id = CAST(:i AS uuid)",
                    i=s.chat_a) is None


def test_a_chat_names_a_task_of_its_own_org_and_a_delete_clears_it(seeded) -> None:
    s = seeded
    p = s.p
    task = g.seed_task(p, p.org_a, ADMIN_A)
    _app_exec(p, p.org_a, "UPDATE wa_chats SET handover_task_id = CAST(:t AS uuid), "
                          "conversation_state = 'pending', state_version = 1 "
                          "WHERE id = CAST(:i AS uuid)", t=task, i=s.chat_a)
    assert str(g.scalar(p, "SELECT handover_task_id FROM wa_chats WHERE id = CAST(:i AS uuid)",
                        i=s.chat_a)) == task
    # An update of another column keeps the link.
    _app_exec(p, p.org_a, "UPDATE wa_chats SET conversation_state = 'open' "
                          "WHERE id = CAST(:i AS uuid)", i=s.chat_a)
    # The delete of the task, as the app role, sets the key NULL (the cascade).
    _app_exec(p, p.org_a, "DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=task)
    row = g.rows(p, "SELECT handover_task_id, conversation_state FROM wa_chats "
                    "WHERE id = CAST(:i AS uuid)", i=s.chat_a)[0]
    assert row.handover_task_id is None and row.conversation_state == "open"
    _exec(p, "UPDATE wa_chats SET conversation_state = NULL, state_version = 0 "
             "WHERE id = CAST(:i AS uuid)", i=s.chat_a)


def test_org_b_cannot_read_or_move_a_thread_of_org_a(seeded) -> None:
    """The acceptance of WB-5a: under RLS, org B sees no chat of org A, and
    an UPDATE of org B on it changes no row."""
    s = seeded
    p = s.p
    eng = create_engine(p.app_url, future=True)
    try:
        with eng.connect() as c, c.begin():
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": p.org_b})
            seen = c.execute(text("SELECT id FROM wa_chats WHERE id = CAST(:i AS uuid)"),
                             {"i": s.chat_a}).all()
            moved = c.execute(text(
                "UPDATE wa_chats SET conversation_state = 'resolved', "
                "state_version = COALESCE(state_version, 0) + 1 "
                "WHERE id = CAST(:i AS uuid)"), {"i": s.chat_a}).rowcount
    finally:
        eng.dispose()
    assert seen == [] and moved == 0
    row = g.rows(p, "SELECT conversation_state, state_version FROM wa_chats "
                    "WHERE id = CAST(:i AS uuid)", i=s.chat_a)[0]
    assert (row.conversation_state, row.state_version) == (None, 0)
