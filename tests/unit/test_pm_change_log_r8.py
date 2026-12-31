"""LOG-3 (task 7215, WS-39): the permanent log of the projects and their sharing.

Spec: ``project-docs/specs/project_management_app.md`` §3.8a.3 to §3.8a.7. R8: a
real Postgres, set with ``TENANT_LADDER_DATABASE_URL``. The requests go through
the real gateway app as a NON-privileged role. The direct changes run as the
owner of the tables, as a person with ``psql`` does.

**The criteria**, each with the change that turns it red (R7):

1. Each act of a member writes one row for each row that it changes, with the
   member and the channel. M1: drop one of the six triggers.
2. A rollback writes no row, and an update of only left-out columns writes none.
   M2: remove a name from ``c_left``.
3. A direct change reads ``direct`` and names the login, also on a connection
   that ran a tenant session before. M3: ``coalesce`` with no ``nullif``.
4. A row never changes, and it stays for 365 days. M4: drop the guard.
5. An organization can be deleted, with shared and private rows. M5: remove the
   test of ``organization`` from the guard, or from the DELETE path of the
   writer. The same test on the UPDATE path is a defence that no case reaches.
6. A delete of a tree writes one row for each project, with its grants, and no
   row for a grant. M6: the parent test on a project, or none on a grant.
   Each path keeps the member of a dispatched run (``on_behalf_of``).
7. Private work gives private rows, and no app reader sees them. A change of the
   private answer gives two rows. M7: a plain policy, or one row.
8. A long value is short and named in ``cut``. M8: no ``pm_change_log_short``.
"""
from __future__ import annotations

import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.unit import test_mcp_edge_task_writes as t
from tests.unit import test_mcp_edge_writes as w
from tests.unit.test_mcp_edge_assignees import world  # noqa: F401  (a fixture)

pytestmark = w._DB_GATE

live_app, live, redis_fake = t.live_app, t.live, t.redis_fake

MEMBER = t.MEMBER
LEAD = "log3-lead@mcpwrites.test"


def _log(live, project: str, entity: str = "") -> list[Any]:
    """The rows of one project, oldest first. The owner of the table reads all."""
    with live.admin.begin() as c:
        return list(c.execute(text(
            "SELECT * FROM pm_change_log WHERE project_id = CAST(:p AS uuid)"
            " AND (:e = '' OR entity = :e) ORDER BY seq"), {"p": project, "e": entity}))


def _last(live) -> int:
    with live.admin.begin() as c:
        return c.execute(text("SELECT coalesce(max(seq), 0) FROM pm_change_log")).scalar_one()


def _since(live, seq: int) -> list[tuple[str, str]]:
    with live.admin.begin() as c:
        return [(r[0], r[1]) for r in c.execute(text(
            "SELECT entity, action FROM pm_change_log WHERE seq > :s ORDER BY seq"), {"s": seq})]


async def _request(live, method: str, path: str, body: Any = None, **headers: str) -> Any:
    r = await t._send(live, method, path, body=body, signed=None, headers=headers)
    assert r.status_code < 300, r.text
    return r


def _mine(live, name: str, *, in_space: bool = True) -> str:
    """A project that MEMBER made, so the member may share, move and delete it."""
    pid = live.seeder.project(name, in_space=in_space)
    for each in (pid, live.seeder.root(pid)):
        live.seeder.one("UPDATE pm_projects SET created_by = :m WHERE id = CAST(:p AS uuid)"
                        " RETURNING id", m=MEMBER, p=each)
    return pid


def _set(live, project: str, clause: str, **params: Any) -> None:
    """A direct change of one project, as a person with ``psql`` makes it."""
    with live.admin.begin() as c:
        c.execute(text(f"UPDATE pm_projects SET {clause} WHERE id = CAST(:p AS uuid)"),
                  {"p": project, **params})


@pytest.fixture
def member_db(live) -> Any:
    """The role of the app, bound to the tenant. FORCE RLS decides what it reads."""
    engine = create_engine(live.app_dsn, future=True)

    def run(sql: str, *, org: str = "", all_rows: str = "", **params: Any) -> list[Any]:
        with engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true),"
                           " set_config('app.change_log_all', :a, true)"),
                      {"o": org or live.org, "a": all_rows})
            got = c.execute(text(sql), params)
            return list(got) if got.returns_rows else []

    yield run
    engine.dispose()


# ── 1. One act of a member ──────────────────────────────────────────────────


async def test_1_each_act_of_a_member_writes_its_rows(live, monkeypatch) -> None:
    home, away = _mine(live, "Log3 home"), _mine(live, "Log3 away")
    space, other_space = live.seeder.root(home), live.seeder.root(away)

    seq = _last(live)
    with monkeypatch.context() as on:
        # With project members on, the maker gets an automatic grant.
        on.setattr(get_settings(), "project_members_orgs", "*")
        made = (await _request(live, "POST", "/projects/nodes",
                               {"name": "Launch", "parent_project_id": space})).json()
    pid = made["id"]
    rows = _log(live, pid)
    assert _since(live, seq)[0] == ("project", "create")
    assert {(r.entity, r.action) for r in rows} == {("project", "create"), ("grant", "create")}
    create, grant = rows[0], rows[1]
    assert (create.actor, create.channel, create.is_private) == (MEMBER, "app", False)
    assert create.before is None and create.after["name"] == "Launch"
    assert create.labels["title"] == "Launch"
    # The automatic grant of the maker (`grant_creator`) wrote no feed row before.
    assert (grant.entity_key, grant.actor, grant.labels) == (MEMBER, MEMBER, {"project": "Launch"})
    assert grant.tx_id == create.tx_id

    async def one(method: str, path: str, body: Any = None, **headers: str) -> Any:
        """The one row that this act writes."""
        before = _last(live)
        await _request(live, method, path, body, **headers)
        assert len(_since(live, before)) == 1, _since(live, before)
        return _log(live, pid)[-1]

    node = f"/projects/nodes/{pid}"
    row = await one("PATCH", node, {"name": "Launch 2027"})
    assert (row.action, row.before, row.after) == (
        "change", {"name": "Launch"}, {"name": "Launch 2027"})
    row = await one("PATCH", node, {"description": "Two"}, **{"X-Actor-Via": "chat:0f0f0f0f"})
    assert row.after == {"description": "Two"} and (row.actor, row.channel) == (MEMBER, "chat")
    _set(live, pid, "lead = :m", m=MEMBER)
    row = await one("POST", f"{node}/grants", {"subject": "org"})
    assert (row.entity, row.action, row.entity_key) == ("grant", "create", "org")
    row = await one("DELETE", f"{node}/grants/{row.entity_id}")
    assert (row.entity, row.action, row.entity_key) == ("grant", "delete", "org")
    assert row.after is None and row.before["subject"] == "org"
    row = await one("POST", f"{node}/move", {"parent_project_id": other_space})
    assert row.before["parent_project_id"] == space
    assert row.after["parent_project_id"] == other_space
    live.seeder.member(LEAD, ["feature:projects"])
    row = await one("PATCH", node, {"lead": LEAD})
    assert (row.before, row.after) == ({"lead": MEMBER}, {"lead": LEAD})
    row = await one("DELETE", node)
    assert (row.entity, row.action, row.actor, row.after) == ("project", "delete", MEMBER, None)
    assert row.before["name"] == "Launch 2027" and row.before["lead"] == LEAD
    assert MEMBER in {g["subject"] for g in row.before["grants"]}
    assert row.labels == {"title": "Launch 2027", "status": "active", "type": "project"}


# ── 2. No row without a change ──────────────────────────────────────────────


async def test_2_a_rollback_and_a_quiet_update_write_none(live) -> None:
    pid = live.seeder.project("Log3 quiet")
    seq = _last(live)
    with live.admin.connect() as c:
        c.execute(text("UPDATE pm_projects SET name = 'gone' WHERE id = CAST(:p AS uuid)"),
                  {"p": pid})
        inside = c.execute(text("SELECT count(*) FROM pm_change_log WHERE seq > :s"),
                           {"s": seq}).scalar_one()
        c.rollback()
    assert inside == 1
    _set(live, pid, "updated_at = now(), position = 7, clickup_id = :c, clickup_kind = 'list'",
         c=uuid.uuid4().hex)
    _set(live, pid, "name = name")
    with live.admin.begin() as c:
        # The upsert of a Share that changes nothing, and a statement with no row.
        c.execute(text(
            "INSERT INTO pm_project_grants (project_id, subject, created_by, organization_id)"
            " VALUES (CAST(:p AS uuid), :s, 'x', CAST(:o AS uuid))"
            " ON CONFLICT (project_id, subject) DO UPDATE SET subject = EXCLUDED.subject"),
            {"p": pid, "s": MEMBER, "o": live.org})
        c.execute(text("UPDATE pm_projects SET name = 'x' WHERE false"))
        c.execute(text("DELETE FROM pm_project_grants WHERE false"))
    assert _since(live, seq) == []


# ── 3. A direct change ──────────────────────────────────────────────────────


async def test_3_a_direct_change_reads_direct_on_a_reused_connection_too(live) -> None:
    pid = live.seeder.project("Log3 direct")
    names = {"o": live.org, "p": pid}
    with live.admin.connect() as c:
        def change(name: str, setup: str = "") -> None:
            with c.begin():
                if setup:
                    c.execute(text(f"SELECT {setup}"))
                c.execute(text("UPDATE pm_projects SET name = :n WHERE id = CAST(:p AS uuid)"),
                          {"n": name, **names})

        login = c.execute(text("SELECT session_user")).scalar_one()
        c.rollback()
        change("fresh")
        # What a tenant session sends. All of it is local to its transaction.
        change("member", "set_config('app.tenant_id', 'x', true),"
                         " set_config('app.actor', 'ann@x.test', true),"
                         " set_config('app.on_behalf_of', '', true),"
                         " set_config('app.channel', 'chat', true),"
                         " set_config('app.stamp', 'chat:1', true)")
        change("after")
        change("named", "set_config('app.actor', 'fix:ann', true)")
        change("odd", f"set_config('app.channel', 'pigeon', true),"
                      f" set_config('app.actor', '{'a' * 400}', true)")
    got = [(r.after["name"], r.actor, r.on_behalf_of, r.channel, r.stamp)
           for r in _log(live, pid, "project")[-5:]]
    assert got == [("fresh", None, None, "direct", None),
                   ("member", "ann@x.test", None, "chat", "chat:1"),
                   ("after", None, None, "direct", None),
                   ("named", "fix:ann", None, "direct", None),
                   ("odd", "a" * 320, None, "app", None)]
    assert {r.db_role for r in _log(live, pid)} == {login}


# ── 4. The guard ────────────────────────────────────────────────────────────


def _old_row(c, org: str, days: int, private: bool = False) -> int:
    return c.execute(text(
        "INSERT INTO pm_change_log (organization_id, at, entity, action, channel, is_private)"
        " VALUES (CAST(:o AS uuid), now() - make_interval(days => :d), 'project', 'change',"
        " 'direct', :v) RETURNING seq"), {"o": org, "d": days, "v": private}).scalar_one()


async def test_4_a_row_never_changes_and_stays_for_a_year(live, member_db) -> None:
    pid = live.seeder.project("Log3 guard")
    seq = _log(live, pid)[0].seq
    for sql, words in (("UPDATE pm_change_log SET actor = 'x' WHERE seq = :s", "never changes"),
                       ("DELETE FROM pm_change_log WHERE seq = :s", "365 days")):
        with pytest.raises(DBAPIError, match=words), live.admin.begin() as c:
            c.execute(text(sql), {"s": seq})
        with pytest.raises(DBAPIError, match=words):
            member_db(sql, s=seq)
    with live.admin.begin() as c:
        old, young = _old_row(c, live.org, 366), _old_row(c, live.org, 364)
        c.execute(text("DELETE FROM pm_change_log WHERE seq = :s"), {"s": old})
    with pytest.raises(DBAPIError, match="365 days"), live.admin.begin() as c:
        c.execute(text("DELETE FROM pm_change_log WHERE seq = :s"), {"s": young})


# ── 5. A delete of the organization ─────────────────────────────────────────


@pytest.mark.parametrize("role", ["owner", "app"])
async def test_5_an_organization_can_still_be_deleted(live, member_db, role) -> None:
    org = str(uuid.uuid4())
    with live.admin.begin() as c:
        c.execute(text("INSERT INTO organization (id, slug, display_name)"
                       " VALUES (:i, :s, 'Log3')"), {"i": org, "s": f"log3-{org[:8]}"})
    seeder = w._Seeder(live.admin, org)
    pid = seeder.project("Shared", in_space=True)
    root = seeder.root(pid)
    seeder.one("UPDATE pm_projects SET archived_root_id = CAST(:r AS uuid)"
               " WHERE id = CAST(:p AS uuid) RETURNING id", r=root, p=pid)
    mine = seeder.project("Mine")
    seeder.one("UPDATE pm_projects SET personal_owner = :m WHERE id = CAST(:p AS uuid)"
               " RETURNING id", m=f"p-{org[:8]}@x.test", p=mine)

    def rows() -> int:
        with live.admin.begin() as c:
            return c.execute(text("SELECT count(*) FROM pm_change_log"
                                  " WHERE organization_id = CAST(:o AS uuid)"),
                             {"o": org}).scalar_one()

    assert rows() > 5
    sql = "DELETE FROM organization WHERE id = CAST(:i AS uuid)"
    if role == "app":
        member_db(sql, org=org, i=org)
    else:
        with live.admin.begin() as c:
            c.execute(text(sql), {"i": org})
    with live.admin.begin() as c:
        assert c.execute(text("SELECT count(*) FROM organization WHERE id = CAST(:i AS uuid)"),
                         {"i": org}).scalar_one() == 0
    assert rows() == 0


# ── 6. A delete of a tree ───────────────────────────────────────────────────


async def test_6_a_tree_delete_keeps_each_project_with_its_grants(live) -> None:
    child = _mine(live, "Log3 child")
    root = live.seeder.root(child)
    leaf = str(live.seeder.one(
        "INSERT INTO pm_projects (name, created_by, parent_project_id, organization_id)"
        " VALUES ('Log3 leaf', :m, CAST(:p AS uuid), CAST(:o AS uuid)) RETURNING id",
        m=MEMBER, p=child, o=live.org))
    # An archived tree: the delete of its root sets `archived_root_id` to NULL.
    for each in (root, child, leaf):
        _set(live, each, "archived_at = now(), archived_root_id = CAST(:r AS uuid)", r=root)
    seq = _last(live)
    await _request(live, "DELETE", f"/projects/nodes/{root}")
    with live.admin.begin() as c:
        rows = list(c.execute(text("SELECT * FROM pm_change_log WHERE seq > :s ORDER BY seq"),
                              {"s": seq}))
    deletes = [r for r in rows if r.action == "delete"]
    assert [(r.entity, str(r.entity_id)) for r in deletes] == [
        ("project", root), ("project", child), ("project", leaf)]
    assert {r.tx_id for r in rows} == {rows[0].tx_id} and {r.actor for r in rows} == {MEMBER}
    assert [[g["subject"] for g in r.before["grants"]] for r in deletes] == [
        [MEMBER], [MEMBER], []]
    # The database also empties `archived_root_id` of a project that is still
    # there. That row can come AFTER the delete row of the same project, so a
    # reader takes the `delete` row as the last state, and never the newest row.
    others = [r for r in rows if r.action != "delete"]
    assert all((r.entity, r.action, r.after) == ("project", "change", {"archived_root_id": None})
               for r in others)
    assert root not in {str(r.entity_id) for r in others}


async def test_6_each_path_keeps_the_member_of_a_dispatched_run(live) -> None:
    pid, gid, seq = str(uuid.uuid4()), str(uuid.uuid4()), _last(live)
    with live.admin.begin() as c:
        c.execute(text("SELECT set_config('app.actor', 'agent:mira', true),"
                       " set_config('app.on_behalf_of', :m, true),"
                       " set_config('app.channel', 'agent', true),"
                       " set_config('app.stamp', 'dispatch:1', true)"), {"m": MEMBER})
        for sql in ("INSERT INTO pm_projects (id, name, created_by, owns_statuses,"
                    " organization_id) VALUES (CAST(:p AS uuid), 'Run', 'x', true,"
                    " CAST(:o AS uuid))",
                    "INSERT INTO pm_project_grants (id, project_id, subject, created_by,"
                    " organization_id) VALUES (CAST(:g AS uuid), CAST(:p AS uuid), 'org', 'x',"
                    " CAST(:o AS uuid))",
                    "UPDATE pm_projects SET name = 'Run 2' WHERE id = CAST(:p AS uuid)",
                    "UPDATE pm_project_grants SET role = 'member' WHERE id = CAST(:g AS uuid)",
                    "DELETE FROM pm_project_grants WHERE id = CAST(:g AS uuid)",
                    "DELETE FROM pm_projects WHERE id = CAST(:p AS uuid)"):
            wanted = {"p": pid, "g": gid, "o": live.org}
            c.execute(text(sql), {k: v for k, v in wanted.items() if f":{k} " in sql})
    assert len(_since(live, seq)) == 6
    assert {(r.actor, r.on_behalf_of, r.channel, r.stamp) for r in _log(live, pid)} == {
        ("agent:mira", MEMBER, "agent", "dispatch:1")}


# ── 7. Private work ─────────────────────────────────────────────────────────


async def test_7_private_work_stays_hidden_from_the_app(live, member_db) -> None:
    owner = f"Own-{uuid.uuid4().hex[:8]}@mcpwrites.test"
    pid = str(uuid.uuid4())
    # The role of the app writes private rows that it cannot read back.
    member_db("INSERT INTO pm_projects (id, name, created_by, owns_statuses, personal_owner,"
              " organization_id) VALUES (CAST(:p AS uuid), 'Secret plan', :m, true, :m,"
              " CAST(:o AS uuid))", p=pid, m=owner, o=live.org)
    member_db("INSERT INTO pm_project_grants (project_id, subject, created_by, organization_id)"
              " VALUES (CAST(:p AS uuid), :m, :m, CAST(:o AS uuid))", p=pid, m=owner, o=live.org)
    member_db("UPDATE pm_projects SET name = 'Secret two' WHERE id = CAST(:p AS uuid)", p=pid)
    member_db("UPDATE pm_project_grants SET role = 'admin'"
              " WHERE project_id = CAST(:p AS uuid)", p=pid)
    member_db("DELETE FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)", p=pid)
    member_db("DELETE FROM pm_projects WHERE id = CAST(:p AS uuid)", p=pid)
    rows = _log(live, pid)
    assert [(r.entity, r.action) for r in rows] == [
        ("project", "create"), ("grant", "create"), ("project", "change"),
        ("grant", "change"), ("grant", "delete"), ("project", "delete")]
    assert {(r.is_private, r.private_owner) for r in rows} == {(True, owner.lower())}
    read = "SELECT seq FROM pm_change_log WHERE project_id = CAST(:p AS uuid)"
    assert member_db(read, p=pid) == []
    assert len(member_db(read, p=pid, all_rows="on")) == 6
    # The setting takes away the private rule only, and never the tenant.
    assert member_db(read, p=pid, all_rows="on", org=str(uuid.uuid4())) == []
    # An UPDATE of a row that the role cannot read matches nothing.
    member_db("UPDATE pm_change_log SET labels = '{}' WHERE project_id = CAST(:p AS uuid)", p=pid)
    assert _log(live, pid)[0].labels["title"] == "Secret plan"


async def test_7_a_change_of_the_private_answer_writes_two_rows(live, member_db) -> None:
    pid = live.seeder.project("Log3 seal")
    _set(live, pid, "sealed_at = now(), name = 'Closed name'")
    private, shared = _log(live, pid, "project")[-2:]
    assert (private.action, private.is_private) == ("change", True)
    assert private.before["name"] == "Log3 seal" and private.after["name"] == "Closed name"
    # The shared row holds only what the team saw.
    assert (shared.action, shared.is_private, shared.after) == ("became_private", False, None)
    assert shared.before["name"] == shared.labels["title"] == "Log3 seal"
    assert "Closed" not in str(shared)

    _set(live, pid, "description = 'hidden words'")
    assert _log(live, pid, "project")[-1].is_private is True
    # The grants of a sealed project are private too. It has no personal owner.
    with live.admin.begin() as c:
        for sql in ("INSERT INTO pm_project_grants (project_id, subject, created_by,"
                    " organization_id) SELECT id, 'org', 'x', organization_id"
                    " FROM pm_projects WHERE id = CAST(:p AS uuid)",
                    "UPDATE pm_project_grants SET role = 'member'"
                    " WHERE subject = 'org' AND project_id = CAST(:p AS uuid)",
                    "DELETE FROM pm_project_grants"
                    " WHERE subject = 'org' AND project_id = CAST(:p AS uuid)"):
            c.execute(text(sql), {"p": pid})
    assert [(r.action, r.is_private, r.private_owner) for r in _log(live, pid, "grant")[-3:]] == [
        ("create", True, None), ("change", True, None), ("delete", True, None)]
    _set(live, pid, "sealed_at = NULL, name = 'Open name', description = NULL")
    private, shared = _log(live, pid, "project")[-2:]
    assert (private.action, private.is_private) == ("change", True)
    assert (shared.action, shared.is_private, shared.before) == ("became_shared", False, None)
    assert shared.after["name"] == shared.labels["title"] == "Open name"
    assert "Closed" not in str(shared) and "hidden" not in str(shared)
    seen = member_db("SELECT action FROM pm_change_log WHERE project_id = CAST(:p AS uuid)"
                     " AND entity = 'project' ORDER BY seq", p=pid)
    assert [r[0] for r in seen] == ["create", "became_private", "became_shared"]


async def test_7_a_grant_that_moves_out_of_private_work_names_no_private_project(live) -> None:
    secret, team = live.seeder.project("Log3 hidden"), live.seeder.project("Log3 seen")
    _set(live, secret, "personal_owner = :m", m=f"g-{secret[:8]}@x.test")
    gid = live.seeder.one(
        "INSERT INTO pm_project_grants (project_id, subject, created_by, organization_id)"
        " VALUES (CAST(:p AS uuid), 'org', 'x', CAST(:o AS uuid)) RETURNING id",
        p=secret, o=live.org)
    live.seeder.one("UPDATE pm_project_grants SET project_id = CAST(:t AS uuid)"
                    " WHERE id = :g RETURNING id", t=team, g=gid)
    private, shared = _log(live, team, "grant")[-2:]
    assert (private.action, private.is_private) == ("change", True)
    assert (shared.action, shared.is_private) == ("became_shared", False)
    assert shared.labels == {"project": "Log3 seen"}
    assert secret not in str(shared) and "hidden" not in str(shared)


# ── 8. A long value ─────────────────────────────────────────────────────────


async def test_8_a_long_value_is_cut_and_named(live) -> None:
    pid = live.seeder.project("Log3 long")
    _set(live, pid, "description = repeat('é', 150000)")
    row = _log(live, pid, "project")[-1]
    assert row.after["description"] == "é" * 100000 and row.cut == {"description": 150000}
    # 60,000 characters are 120,000 bytes, and the limit counts characters.
    _set(live, pid, "description = repeat('é', 60000)")
    row = _log(live, pid, "project")[-1]
    assert row.cut == {"description": 150000}, "the old side was long"
    assert row.after["description"] == "é" * 60000
    _set(live, pid, "description = 'short'")
    row = _log(live, pid, "project")[-1]
    assert row.cut is None and row.before["description"] == "é" * 60000
    with live.admin.begin() as c:
        # The JSON rule. No logged table has a JSON column before LOG-4.
        got = c.execute(text(
            "SELECT pm_change_log_short(jsonb_build_object('o', jsonb_build_object('k',"
            " repeat('x', 100001)), 'a', jsonb_build_array(repeat('x', 100001)), 'n', 1))"
        )).scalar_one()
    assert got == {"o": {"k": None}, "a": [], "n": 1}


# ── 9. Many rows ────────────────────────────────────────────────────────────


async def test_9_one_statement_over_many_rows_keeps_them_all_in_one_act(live) -> None:
    with live.admin.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "INSERT INTO pm_projects (name, created_by, owns_statuses, organization_id)"
            " SELECT 'Many ' || n, 'x', true, CAST(:o AS uuid) FROM generate_series(1, 500) n"
            " RETURNING id"), {"o": live.org})]
        c.execute(text("UPDATE pm_projects SET lead = 'ann@x.test'"
                       " WHERE id = ANY(CAST(:i AS uuid[]))"), {"i": ids})
        c.execute(text("DELETE FROM pm_projects WHERE id = ANY(CAST(:i AS uuid[]))"), {"i": ids})
    with live.admin.begin() as c:
        got = {r[0]: tuple(r[1:]) for r in c.execute(text(
            "SELECT action, count(*), count(DISTINCT project_id), count(DISTINCT tx_id)"
            " FROM pm_change_log WHERE project_id = ANY(CAST(:i AS uuid[])) GROUP BY 1"),
            {"i": ids})}
        config = c.execute(text("SELECT proconfig FROM pg_proc"
                                " WHERE oid = 'pm_change_log_write'::regproc")).scalar_one()
    assert got == dict.fromkeys(("create", "change", "delete"), (500, 500, 1))
    # Without it the planner compiles each write: 20 ms for one row, not 0.8 ms.
    assert "jit=off" in config
