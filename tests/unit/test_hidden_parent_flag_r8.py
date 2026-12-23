"""Task 3852: ``parent_hidden``, the move guard and no id of a hidden parent, on a real database (R8).

``project_management_app.md`` §14.9 rule 4: a hidden space is never named.
A member who sees a child space but not its parent got the parent's id from
the tree. Slice 2 (task 3885) sends ``null`` there. This slice adds the flag
that the clients read first, and a guard on the one write that a null parent
id would turn into a real act.

Access is HIGH, and hermetic fakes agree with whatever SQL they get, so this
file runs the real routes on a promoted catalog, as a NON-privileged role
that FORCE ROW LEVEL SECURITY binds. The world is the one of
``test_projects_write_authority.py``. Each test makes its own rows.

* The member who sees the child and not its parent gets ``parent_hidden:
  true`` on the tree, the node list, the node read and a write echo. A member
  who sees both gets ``false``.
* ``move_node`` refuses that member a move to the top level (403), with words
  that name no parent. It allows a top-level move to a member who sees the
  parent, and it does not refuse a reorder under the same parent.
* The member's own Area says ``false``: its parent is in the personal tree,
  not in the team rows. A team node under another member's personal root
  (migration 297) says ``true`` to its lead, who gets the 403, and ``false``
  to the owner of that root.
* The chat refuses before its card, through the real gateway.

**Slice 2 (task 3885).** That member gets no id of the hidden parent: no
body of the tree, the node list, the node read, a write echo, the 412 of a
stale ``If-Match``, the status set or the lanes holds it. The controls keep
the id where it is not hidden: for a member who sees the parent, for the
owner of a personal root, and for a visible parent under a hidden status
owner. A hidden grandparent that owns the lanes is masked as "a space you
cannot see".

Run (one private ladder database)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://...
    uv run pytest tests/unit/test_hidden_parent_flag_r8.py -v -rs

**The mutations (R7).** Each one turned the named test red.

* M1. ``tree.attach_parent_hidden``: stamp ``False`` on every node.
  ``test_r8_the_member_who_cannot_see_the_parent_gets_the_flag``.
* M2. ``tree.attach_parent_hidden``: treat every parent outside *known* as
  hidden (drop the ``project_clause`` read).
  ``test_r8_a_member_who_sees_both_gets_false``.
* M3. ``tree.move_node``: drop the guard.
  ``test_r8_the_guard_refuses_a_move_to_the_top_level``.
* M4. ``tree.move_node``: refuse every null move of a node with a parent.
  ``test_r8_a_member_who_sees_the_parent_moves_it_to_the_top``.
* M5. ``tree.attach_parent_hidden``: drop the null of the id.
  ``test_r8_slice_two_no_body_names_the_hidden_parent``.
* M6. ``tree.attach_parent_hidden``: null every parent id.
  ``test_r8_slice_two_a_member_who_sees_the_parent_keeps_its_id``.
* M7. ``tree.require_node_precondition``: send the plain row.
  ``test_r8_slice_two_no_body_names_the_hidden_parent`` (the 412).
* M8. ``admin.describe_status_set`` or ``admin.list_statuses``: send the owner
  as it is. ``test_r8_slice_two_a_hidden_grandparent_owner_is_masked``.
* M10. ``admin._shown_lanes``: send each lane as it is.
  ``test_r8_slice_two_no_body_names_the_hidden_parent`` (the preview).
* M11. ``tree.portfolio_project_rows``: send ``parent_id`` as it is.
  ``test_projects_summary_r8.py::...test_the_granted_project_has_a_row``.
* M12. ``admin._resolve_set_choice``: drop the visibility load of
  ``copy_from``. ``test_r8_hp3_a_preview_copies_no_hidden_project``.
* M13. ``admin.set_status_set``: echo the owner as it is.
  ``test_r8_hp3_the_change_echo_names_no_hidden_owner``.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("skill_projects", reason="skill-projects not installed")

from sqlalchemy import text

from tests.unit import test_mcp_edge_delete as d
from tests.unit import test_mcp_edge_writes as w
from tests.unit._projects_agent_fakes import approve
from tests.unit.test_projects_grant_tools_r8 import OUTSIDER, _private
from tests.unit.test_projects_write_authority import (  # noqa: F401 — the fixtures
    ADMIN,
    LEAD,
    _as,
    _chat,
    live,
    live_app,
    redis_fake,
    world,
)

pytestmark = w._DB_GATE


def _name() -> str:
    return f"h3852 {uuid.uuid4().hex[:6]}"


def _child(wld: Any, parent: str, *, lead: str | None = None) -> str:
    """A project under *parent*, granted to OUTSIDER and led by *lead*."""
    pid = str(wld.seeder.one(
        "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
        " timezone, owns_statuses, parent_project_id, lead) VALUES (:n, 'active', 'manual',"
        " :c, CAST(:o AS uuid), 'Asia/Kolkata', true, CAST(:p AS uuid), :l) RETURNING id",
        n=_name(), c=LEAD, o=wld.org, p=parent, l=lead))
    d._grant(wld.seeder, pid, OUTSIDER)
    return pid


def _row(wld: Any, pid: str) -> Any:
    with wld.admin.begin() as c:
        return c.execute(text(
            "SELECT parent_project_id, position FROM pm_projects WHERE id = CAST(:i AS uuid)"),
            {"i": pid}).first()


def _find(rows: list[dict[str, Any]], pid: str) -> dict[str, Any] | None:
    for row in rows:
        if row.get("id") == pid:
            return row
        found = _find(row.get("children") or [], pid)
        if found is not None:
            return found
    return None


def _words() -> str:
    from gateway.routes.projects.tree import HIDDEN_PARENT_MOVE_REFUSED

    return HIDDEN_PARENT_MOVE_REFUSED


async def _flags(wld: Any, who: str, pid: str) -> dict[str, Any]:
    """The flag on each read that returns the node."""
    tree = (await _as(wld, who, "GET", "/projects/tree")).json()
    listed = (await _as(wld, who, "GET", "/projects/nodes")).json()
    node = await _as(wld, who, "GET", f"/projects/nodes/{pid}")
    assert node.status_code == 200, node.text
    in_tree = _find(tree["rows"], pid)
    in_list = next(r for r in listed["rows"] if r["id"] == pid)
    return {"tree": in_tree["parent_hidden"], "nodes": in_list["parent_hidden"],
            "node": node.json()["parent_hidden"], "tree_row": in_tree,
            "top": any(r["id"] == pid for r in tree["rows"])}


async def test_r8_the_member_who_cannot_see_the_parent_gets_the_flag(live) -> None:  # noqa: F811
    parent = _private(live, _name())
    child = _child(live, parent)
    assert (await _as(live, OUTSIDER, "GET", f"/projects/nodes/{parent}")).status_code == 404
    got = await _flags(live, OUTSIDER, child)
    assert got["top"], "the child draws at the top for the outsider"
    assert (got["tree"], got["nodes"], got["node"]) == (True, True, True)
    # A write echo carries it too.
    patched = await _as(live, OUTSIDER, "PATCH", f"/projects/nodes/{child}",
                        {"description": "h3852"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["parent_hidden"] is True


async def test_r8_a_member_who_sees_both_gets_false(live) -> None:  # noqa: F811
    parent = _private(live, _name())
    child = _child(live, parent)
    got = await _flags(live, LEAD, child)
    assert not got["top"], "the child draws under its parent for the lead"
    assert (got["tree"], got["nodes"], got["node"]) == (False, False, False)
    assert (await _flags(live, LEAD, parent))["tree"] is False
    # A node made under a visible parent says false in its echo.
    made = await _as(live, OUTSIDER, "POST", "/projects/nodes",
                     {"name": _name(), "parent_project_id": child})
    assert made.status_code == 201, made.text
    assert made.json()["parent_hidden"] is False


async def test_r8_the_guard_refuses_a_move_to_the_top_level(live) -> None:  # noqa: F811
    """OUTSIDER leads the child, so only the guard can refuse this move."""
    parent = _private(live, _name())
    child = _child(live, parent, lead=OUTSIDER)
    r = await _as(live, OUTSIDER, "POST", f"/projects/nodes/{child}/move",
                  {"parent_project_id": None})
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == _words()
    assert str(_row(live, child).parent_project_id) == parent, "the child stays in its parent"


async def test_r8_a_member_who_sees_the_parent_moves_it_to_the_top(live) -> None:  # noqa: F811
    parent = _private(live, _name())
    child = _child(live, parent, lead=OUTSIDER)
    r = await _as(live, LEAD, "POST", f"/projects/nodes/{child}/move",
                  {"parent_project_id": None})
    assert r.status_code == 200, r.text
    assert r.json()["parent_hidden"] is False
    assert _row(live, child).parent_project_id is None


async def test_r8_a_reorder_under_the_same_parent_is_not_refused(live) -> None:  # noqa: F811
    parent = _private(live, _name())
    child = _child(live, parent, lead=OUTSIDER)
    r = await _as(live, LEAD, "POST", f"/projects/nodes/{child}/move",
                  {"parent_project_id": parent, "position": 7.5})
    assert r.status_code == 200, r.text
    assert r.json()["parent_hidden"] is False
    row = _row(live, child)
    assert str(row.parent_project_id) == parent and row.position == 7.5


async def test_r8_the_members_own_area_has_a_visible_parent(live) -> None:  # noqa: F811
    """The personal tree. Its parent is in the response, but not in the team
    rows that ``get_tree`` passes as *known*, so the tree asks
    ``project_clause``. A true answer here would make the chat refuse to
    reorder the member's own Areas."""
    made = await _as(live, OUTSIDER, "POST", "/projects/my/areas", {"name": _name()})
    assert made.status_code == 201, made.text
    area = made.json()["id"]
    tree = (await _as(live, OUTSIDER, "GET", "/projects/tree")).json()
    in_tree = _find(tree["personal"], area)
    assert in_tree is not None and in_tree["parent_hidden"] is False
    node = await _as(live, OUTSIDER, "GET", f"/projects/nodes/{area}")
    assert node.status_code == 200, node.text
    assert node.json()["parent_hidden"] is False


async def test_r8_a_team_node_under_another_members_personal_root(live) -> None:  # noqa: F811
    """Migration 297 can keep a TEAM node under a personal root. Its owner
    sees the root, and no one else does. So the flag is true for the lead of
    the team node, and the guard refuses that lead a move to the top level.
    The owner sees the parent, so the guard lets the owner's move go on to
    the checks that follow it."""
    # One personal root for each member (`uq_pm_projects_personal_root`), so
    # the route makes it or returns the one that exists.
    mine = await _as(live, OUTSIDER, "POST", "/projects/my/project")
    assert mine.status_code == 201, mine.text
    root = mine.json()["id"]
    team = _child(live, root, lead=LEAD)
    d._grant(live.seeder, team, LEAD)
    lead_view = (await _as(live, LEAD, "GET", f"/projects/nodes/{team}")).json()
    assert lead_view["parent_hidden"] is True
    owner_view = (await _as(live, OUTSIDER, "GET", f"/projects/nodes/{team}")).json()
    assert owner_view["parent_hidden"] is False
    r = await _as(live, LEAD, "POST", f"/projects/nodes/{team}/move",
                  {"parent_project_id": None})
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == _words()
    assert str(_row(live, team).parent_project_id) == root


async def test_r8_the_chat_refuses_before_its_card(live, monkeypatch) -> None:  # noqa: F811
    """Through the real gateway: the node read carries the flag, and the
    chat posts no move."""
    from skill_projects import guarded as G

    parent = _private(live, _name())
    child = _child(live, parent, lead=OUTSIDER)
    asked = approve(monkeypatch)
    out = await _chat(live, monkeypatch, OUTSIDER,
                      lambda: G.move_project(child, to_top_level=True))
    assert out == G.HIDDEN_PARENT_REFUSAL
    assert asked == []
    assert str(_row(live, child).parent_project_id) == parent


# --- Task 3885, slice 2: no id of a hidden parent --------------------------


async def _with_if_match(wld: Any, who: str, method: str, path: str,
                         body: dict[str, Any], if_match: str) -> Any:
    """``_as`` with an ``If-Match`` header, for the 412 body."""
    import json

    import httpx
    from gateway.main import app as gateway_app

    headers = {"Authorization": f"Bearer {d.tw.INTERNAL}", "X-User-Email": who,
               "Content-Type": "application/json", "If-Match": if_match}

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.request(method, path, headers=headers,
                                        content=json.dumps(body).encode())
    return await d.tw._in_scope(wld, go)


def _inheriting(wld: Any, parent: str) -> str:
    """A project under *parent* that owns no lanes, granted to OUTSIDER."""
    pid = str(wld.seeder.one(
        "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
        " timezone, owns_statuses, parent_project_id, lead) VALUES (:n, 'active', 'manual',"
        " :c, CAST(:o AS uuid), 'Asia/Kolkata', false, CAST(:p AS uuid), NULL) RETURNING id",
        n=_name(), c=LEAD, o=wld.org, p=parent))
    d._grant(wld.seeder, pid, OUTSIDER)
    return pid


def _lane(wld: Any, owner: str) -> str:
    return str(wld.seeder.one(
        "INSERT INTO pm_task_statuses (project_id, name, color, position, category,"
        " organization_id) VALUES (CAST(:p AS uuid), 'Todo', 'gray', 0, 'todo',"
        " CAST(:o AS uuid)) RETURNING id", p=owner, o=wld.org))


def _hidden(word: str) -> str:
    from gateway.routes.projects.admin import HIDDEN_SPACE_NAME

    assert HIDDEN_SPACE_NAME == word
    return word


async def test_r8_slice_two_no_body_names_the_hidden_parent(live) -> None:  # noqa: F811
    parent = _private(live, _name())
    lane = _lane(live, parent)
    child = _child(live, parent)
    bodies: dict[str, str] = {}
    for what, path in (("tree", "/projects/tree"), ("nodes", "/projects/nodes"),
                       ("node", f"/projects/nodes/{child}"),
                       ("status set", f"/projects/nodes/{child}/status-set"),
                       ("lanes", f"/projects/nodes/{child}/statuses")):
        r = await _as(live, OUTSIDER, "GET", path)
        assert r.status_code == 200, (what, r.text)
        bodies[what] = r.text
    patched = await _as(live, OUTSIDER, "PATCH", f"/projects/nodes/{child}",
                        {"description": "h3885"})
    assert patched.status_code == 200, patched.text
    bodies["echo"] = patched.text
    stale = await _with_if_match(live, OUTSIDER, "PATCH", f"/projects/nodes/{child}",
                                 {"description": "h3885 b"}, '"2001-01-01T00:00:00+00:00"')
    assert stale.status_code == 412, stale.text
    bodies["412"] = stale.text
    # Review P1 of PR 4794: the preview of "inherit" shows the lanes of the
    # hidden parent. The lanes show, and the parent's id does not.
    preview = await _as(live, OUTSIDER, "POST", f"/projects/nodes/{child}/status-set/preview",
                        {"mode": "inherit"})
    assert preview.status_code == 200, preview.text
    assert [r["id"] for r in preview.json()["lanes"]] == [lane]
    assert preview.json()["lanes"][0]["project_id"] is None
    bodies["preview"] = preview.text
    for what, body in bodies.items():
        assert parent not in body, f"the {what} names the hidden parent"
    node = (await _as(live, OUTSIDER, "GET", f"/projects/nodes/{child}")).json()
    assert node["parent_project_id"] is None and node["parent_hidden"] is True
    current = stale.json()["detail"]["current"]
    assert current["parent_project_id"] is None and current["parent_hidden"] is True
    # The child owns its lanes, so the owner shows. Inheriting would take the
    # lanes of the hidden parent, and that one is masked.
    info = (await _as(live, OUTSIDER, "GET", f"/projects/nodes/{child}/status-set")).json()
    assert info["owner_id"] == child and info["owner_hidden"] is False
    assert info["inherit_from_id"] is None and info["inherit_from_hidden"] is True
    assert info["inherit_from_name"] == _hidden("a space you cannot see")


async def test_r8_slice_two_a_member_who_sees_the_parent_keeps_its_id(live) -> None:  # noqa: F811
    parent = _private(live, _name())
    child = _child(live, parent)
    node = (await _as(live, LEAD, "GET", f"/projects/nodes/{child}")).json()
    assert node["parent_project_id"] == parent and node["parent_hidden"] is False
    tree = (await _as(live, LEAD, "GET", "/projects/tree")).json()
    assert _find(tree["rows"], child)["parent_project_id"] == parent
    info = (await _as(live, LEAD, "GET", f"/projects/nodes/{child}/status-set")).json()
    assert info["inherit_from_id"] == parent and info["inherit_from_hidden"] is False


async def test_r8_slice_two_the_owner_of_a_personal_root_keeps_its_id(live) -> None:  # noqa: F811
    """Migration 297: a team node under a personal root. Its owner sees the
    root, and the id stays. Its lead does not, and the id goes."""
    mine = await _as(live, OUTSIDER, "POST", "/projects/my/project")
    assert mine.status_code == 201, mine.text
    root = mine.json()["id"]
    team = _child(live, root, lead=LEAD)
    d._grant(live.seeder, team, LEAD)
    owner_view = await _as(live, OUTSIDER, "GET", f"/projects/nodes/{team}")
    assert owner_view.json()["parent_project_id"] == root
    lead_view = await _as(live, LEAD, "GET", f"/projects/nodes/{team}")
    assert lead_view.json()["parent_project_id"] is None
    assert root not in lead_view.text


async def test_r8_slice_two_a_hidden_grandparent_owner_is_masked(live) -> None:  # noqa: F811
    """The lanes come from a space two levels up that the member cannot see,
    under a parent that the member sees. The parent keeps its id. The owner
    and the inherit target are masked, and so is each lane row."""
    grand = _private(live, _name())
    lane = _lane(live, grand)
    mid = _inheriting(live, grand)
    leaf = _inheriting(live, mid)
    node = (await _as(live, OUTSIDER, "GET", f"/projects/nodes/{leaf}")).json()
    assert node["parent_project_id"] == mid and node["parent_hidden"] is False
    info_r = await _as(live, OUTSIDER, "GET", f"/projects/nodes/{leaf}/status-set")
    assert info_r.status_code == 200, info_r.text
    info = info_r.json()
    assert info["owner_id"] is None and info["owner_hidden"] is True
    assert info["owner_name"] == _hidden("a space you cannot see")
    assert info["inherit_from_id"] is None and info["inherit_from_hidden"] is True
    lanes_r = await _as(live, OUTSIDER, "GET", f"/projects/nodes/{leaf}/statuses")
    assert lanes_r.status_code == 200, lanes_r.text
    lanes = lanes_r.json()
    assert lanes["owner_id"] is None and lanes["owner_hidden"] is True
    assert [r["id"] for r in lanes["rows"]] == [lane]
    assert lanes["rows"][0]["project_id"] is None
    for body in (info_r.text, lanes_r.text):
        assert grand not in body
    # The control: the lead sees the space, and every id stays.
    lead = (await _as(live, LEAD, "GET", f"/projects/nodes/{leaf}/statuses")).json()
    assert lead["owner_id"] == grand and lead["rows"][0]["project_id"] == grand


# --- Task 6484 (HP-3): the status-set preview and the change echo ----------


def _space_for(wld: Any, who: str) -> str:
    """A space that only *who* is granted, with a Todo and a Done lane."""
    pid = str(wld.seeder.one(
        "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
        " timezone, owns_statuses, lead) VALUES (:n, 'active', 'manual', :c,"
        " CAST(:o AS uuid), 'Asia/Kolkata', true, :l) RETURNING id",
        n=_name(), c=who, o=wld.org, l=who))
    d._grant(wld.seeder, pid, who)
    _lane(wld, pid)
    wld.seeder.one(
        "INSERT INTO pm_task_statuses (project_id, name, color, position, category,"
        " organization_id) VALUES (CAST(:p AS uuid), 'Done', 'green', 1, 'done',"
        " CAST(:o AS uuid)) RETURNING id", p=pid, o=wld.org)
    return pid


def _project_for(wld: Any, parent: str, who: str) -> str:
    """A project under *parent* with its own lanes, granted to *who*."""
    pid = str(wld.seeder.one(
        "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
        " timezone, owns_statuses, parent_project_id, lead) VALUES (:n, 'active', 'manual',"
        " :c, CAST(:o AS uuid), 'Asia/Kolkata', true, CAST(:p AS uuid), NULL) RETURNING id",
        n=_name(), c=LEAD, o=wld.org, p=parent))
    d._grant(wld.seeder, pid, who)
    return pid


async def test_r8_hp3_a_preview_copies_no_hidden_project(live) -> None:  # noqa: F811
    """``copy_from`` names a project that the member cannot see: 404, as a
    direct link is. Before task 6484 the preview showed its lanes."""
    hidden = _space_for(live, LEAD)
    mine = _space_for(live, OUTSIDER)
    child = _project_for(live, mine, OUTSIDER)
    r = await _as(live, OUTSIDER, "POST", f"/projects/nodes/{child}/status-set/preview",
                  {"mode": "own", "copy_from": hidden})
    assert r.status_code == 404, r.text
    assert hidden not in r.text and "Done" not in r.text
    # The control: a project that the member sees copies as before.
    seen = await _as(live, OUTSIDER, "POST", f"/projects/nodes/{child}/status-set/preview",
                     {"mode": "own", "copy_from": mine})
    assert seen.status_code == 200, seen.text
    assert sorted(lane["name"] for lane in seen.json()["lanes"]) == ["Done", "Todo"]


async def test_r8_hp3_the_change_echo_names_no_hidden_owner(live) -> None:  # noqa: F811
    """ADMIN may change settings, and sees only what is granted. A switch to
    "inherit" under a space that ADMIN cannot see echoes no id of it."""
    hidden = _space_for(live, LEAD)
    child = _project_for(live, hidden, ADMIN)
    r = await _as(live, ADMIN, "POST", f"/projects/nodes/{child}/status-set",
                  {"mode": "inherit"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["owner_id"] is None and body["owner_hidden"] is True
    assert hidden not in r.text
    # The control: under a space that ADMIN sees, the owner shows.
    shown = _space_for(live, ADMIN)
    other = _project_for(live, shown, ADMIN)
    r2 = await _as(live, ADMIN, "POST", f"/projects/nodes/{other}/status-set",
                   {"mode": "inherit"})
    assert r2.status_code == 200, r2.text
    assert r2.json()["owner_id"] == shown and r2.json()["owner_hidden"] is False

