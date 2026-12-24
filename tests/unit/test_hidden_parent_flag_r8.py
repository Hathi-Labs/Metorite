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

**Row HP-3a (task 6484).** The same rule for two more ids. No node body
names a hidden archive root (``archived_root_hidden``), and a restore of such
a node is refused in words that hold no id. No body of a type, a tag or a
field names a hidden owner (``owner_hidden``), and an org-wide row stays
apart from it. The reach half is ``test_shared_vocab_reach_r8.py``, and the
team view is ``test_teams_read_model_r8.py``.

**Task 2886.** The tree and the node list with a ``team`` value keep the same
rule. A node of one team under a parent of another team is a top there, and
only a member who cannot read the parent gets no id of it.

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
* M14. ``tree.attach_parent_hidden``: drop the null of ``archived_root_id``.
  ``test_r8_hp3a_no_node_body_names_the_hidden_archive_root``.
* M15. ``tree.attach_parent_hidden``: copy ``parent_hidden`` into
  ``archived_root_hidden``. ``test_r8_hp3a_a_hidden_middle_project_...`` and
  ``test_r8_hp3a_a_node_archived_by_itself_keeps_its_own_id``.
* M16. ``tree.attach_parent_hidden``: hide each archive root that is not the
  node. ``test_r8_hp3a_a_member_who_sees_the_archive_root_keeps_the_id``.
* M17. ``tree.unarchive_node``: drop the refusal of a hidden root.
  ``test_r8_hp3a_the_restore_is_refused_with_no_id_and_no_name``.
* M18. ``core.attach_owner_hidden``: drop the null of the id.
  ``test_r8_hp3a_no_vocabulary_body_names_the_hidden_owner``.
* M19. ``core.attach_owner_hidden``: flag an org-wide row too. The same test.
* M20 to M25. Each of the six routes sends its rows with no mask: the list
  and the create echo of the types, the tags and the fields. The same test,
  in the case of that kind.
* M26. ``core.visible_parent_ids``: drop the agent from the visibility.
  ``test_r8_hp3a_a_pin_that_leaves_out_the_root_masks_it``.
* M27. ``skill_projects.writes.owner_refusal``: answer "" always.
  ``test_r8_hp3a_the_chat_refuses_an_edit_before_its_card``.
* M28. ``skill_projects.guarded.unarchive_project``: drop the flag check.
  ``test_r8_hp3a_the_restore_is_refused_with_no_id_and_no_name`` (the chat).

The mask of the reach is M6 of ``test_shared_vocab_reach_r8.py``. The mask of
the team view is in ``test_teams_read_model_r8.py``.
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
    VIEWER,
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


# --- Task 6484, row HP-3a: the archive root, and the owner of a vocabulary row


async def _archive(wld: Any, root: str) -> None:
    """LEAD archives *root* through the real route, so the whole tree is filed."""
    r = await _as(wld, LEAD, "POST", f"/projects/nodes/{root}/archive")
    assert r.status_code == 200, r.text


def _filed(wld: Any, pid: str) -> tuple[bool, str]:
    with wld.admin.begin() as c:
        row = c.execute(text(
            "SELECT archived_at, archived_root_id FROM pm_projects"
            " WHERE id = CAST(:i AS uuid)"), {"i": pid}).first()
    return row.archived_at is not None, str(row.archived_root_id)


async def _node_bodies(wld: Any, who: str, pid: str) -> dict[str, tuple[dict[str, Any], str]]:
    """Each body that carries the node: ``{what: (the row, the whole text)}``.

    Each entry FINDS the row, so a body without the node fails here and does
    not pass a search for the hidden id on nothing.
    """
    tree = await _as(wld, who, "GET", "/projects/tree")
    listed = await _as(wld, who, "GET", "/projects/nodes")
    node = await _as(wld, who, "GET", f"/projects/nodes/{pid}")
    echo = await _as(wld, who, "PATCH", f"/projects/nodes/{pid}", {"description": _name()})
    stale = await _with_if_match(wld, who, "PATCH", f"/projects/nodes/{pid}",
                                 {"description": _name()}, '"2001-01-01T00:00:00+00:00"')
    assert [r.status_code for r in (tree, listed, node, echo, stale)] == [
        200, 200, 200, 200, 412], (node.text, echo.text, stale.text)
    in_tree = _find(tree.json()["rows"], pid)
    in_list = _find(listed.json()["rows"], pid)
    assert in_tree is not None and in_list is not None
    return {"tree": (in_tree, tree.text), "nodes": (in_list, listed.text),
            "node": (node.json(), node.text), "echo": (echo.json(), echo.text),
            "412": (stale.json()["detail"]["current"], stale.text)}


def _asks_somebody() -> str:
    from gateway.routes.projects.tree import HIDDEN_ARCHIVE_ROOT_REFUSED

    # The spec's words (acceptance A3), written out so a change of the copy fails.
    assert HIDDEN_ARCHIVE_ROOT_REFUSED == (
        "This was archived together with a space or project that you cannot open. "
        "Ask a person who can open it to restore it.")
    return HIDDEN_ARCHIVE_ROOT_REFUSED


async def test_r8_hp3a_no_node_body_names_the_hidden_archive_root(live) -> None:  # noqa: F811
    """A1. The archive of a hidden space filed a child that the member sees."""
    space = _private(live, _name())
    child = _child(live, space)
    await _archive(live, space)
    assert _filed(live, child) == (True, space), "the world: the space filed the child"
    for what, (row, body) in (await _node_bodies(live, OUTSIDER, child)).items():
        assert row["archived_at"], what
        assert row["archived_root_id"] is None and row["archived_root_hidden"] is True, what
        assert space not in body, f"the {what} names the hidden archive root"


async def test_r8_hp3a_a_hidden_middle_project_under_a_visible_parent(live) -> None:  # noqa: F811
    """A1. The archive of a project in the MIDDLE of the tree, that the member
    cannot see. The parent of the leaf is visible, so the two flags differ."""
    space = _private(live, _name())
    middle = str(live.seeder.one(
        "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
        " timezone, owns_statuses, parent_project_id) VALUES (:n, 'active', 'manual', :c,"
        " CAST(:o AS uuid), 'Asia/Kolkata', true, CAST(:p AS uuid)) RETURNING id",
        n=_name(), c=LEAD, o=live.org, p=space))
    parent = _child(live, middle)
    leaf = _child(live, parent)
    await _archive(live, middle)
    assert _filed(live, leaf) == (True, middle) and _filed(live, space)[0] is False
    for what, (row, body) in (await _node_bodies(live, OUTSIDER, leaf)).items():
        assert row["parent_project_id"] == parent and row["parent_hidden"] is False, what
        assert row["archived_root_id"] is None and row["archived_root_hidden"] is True, what
        assert middle not in body and space not in body, what


async def test_r8_hp3a_a_member_who_sees_the_archive_root_keeps_the_id(live) -> None:  # noqa: F811
    """A2. The control of the two tests above."""
    space = _private(live, _name())
    child = _child(live, space)
    await _archive(live, space)
    for what, (row, _body) in (await _node_bodies(live, LEAD, child)).items():
        assert row["archived_root_id"] == space and row["archived_root_hidden"] is False, what


async def test_r8_hp3a_a_node_archived_by_itself_keeps_its_own_id(live) -> None:  # noqa: F811
    """A2. The parent is hidden, and the node filed itself."""
    space = _private(live, _name())
    child = _child(live, space)
    await _archive(live, child)
    for what, (row, _body) in (await _node_bodies(live, OUTSIDER, child)).items():
        assert row["parent_hidden"] is True, what
        assert row["archived_root_id"] == child and row["archived_root_hidden"] is False, what


async def test_r8_hp3a_an_archive_root_in_another_members_personal_tree(live) -> None:  # noqa: F811
    """A team node under the personal root of OUTSIDER (migration 297). The
    owner sees the root, and the lead of the team node does not."""
    mine = await _as(live, OUTSIDER, "POST", "/projects/my/project")
    assert mine.status_code == 201, mine.text
    root = mine.json()["id"]
    team = _child(live, root, lead=LEAD)
    d._grant(live.seeder, team, LEAD)
    # The root itself stays live: other tests of this module use it.
    with live.admin.begin() as c:
        c.execute(text("UPDATE pm_projects SET archived_at = now(), archived_root_id ="
                       " CAST(:r AS uuid) WHERE id = CAST(:t AS uuid)"), {"r": root, "t": team})
    lead = await _as(live, LEAD, "GET", f"/projects/nodes/{team}")
    assert lead.json()["archived_root_hidden"] is True and root not in lead.text
    owner = (await _as(live, OUTSIDER, "GET", f"/projects/nodes/{team}")).json()
    assert owner["archived_root_id"] == root and owner["archived_root_hidden"] is False


async def test_r8_hp3a_the_restore_is_refused_with_no_id_and_no_name(
        live, monkeypatch) -> None:  # noqa: F811
    """A3 and A5. The route answers 422 in the spec's words and changes no
    row. The chat refuses too, before any card."""
    from skill_projects import guarded as G

    name = _name()
    space = _private(live, name)
    child = _child(live, space, lead=OUTSIDER)
    await _archive(live, space)
    r = await _as(live, OUTSIDER, "POST", f"/projects/nodes/{child}/unarchive")
    assert r.status_code == 422, r.text
    assert r.json() == {"detail": _asks_somebody()}
    assert space not in r.text and name not in r.text
    asked = approve(monkeypatch)
    out = await _chat(live, monkeypatch, OUTSIDER, lambda: G.unarchive_project(child))
    assert out == G.HIDDEN_ARCHIVE_REFUSAL and asked == []
    assert space not in out and name not in out
    assert _filed(live, child) == (True, space) and _filed(live, space) == (True, space)
    # The control: a member who sees the root keeps the refusal of today.
    seen = await _as(live, LEAD, "POST", f"/projects/nodes/{child}/unarchive")
    assert seen.status_code == 422, seen.text
    assert f"filed as part of project {space}'s archive" in seen.json()["detail"]
    assert _filed(live, child) == (True, space)


# --- Task 2886: the same rule under a `team` value of the two tree reads ----


@pytest.fixture
def two_teams(live, monkeypatch):  # noqa: F811
    """Team H holds the child, and team P holds its parent. OUTSIDER is in
    team H only, and VIEWER in both. ``TEAMS_ORGS`` holds the tenant."""
    from types import SimpleNamespace

    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "teams_orgs", live.org, raising=False)
    groups = {}
    for key, members in (("h", (OUTSIDER, VIEWER)), ("p", (VIEWER,))):
        slug = f"team-{key}-{uuid.uuid4().hex[:6]}"
        gid = str(live.seeder.one(
            "INSERT INTO org_group (organization_id, slug, display_name)"
            " VALUES (CAST(:o AS uuid), :s, :s) RETURNING id", o=live.org, s=slug))
        for email in members:
            live.seeder.one(
                "INSERT INTO org_group_member (group_id, user_id) SELECT CAST(:g AS uuid),"
                " id FROM app_user WHERE lower(email) = :e RETURNING user_id",
                g=gid, e=email)
        groups[key] = (slug, gid)
    parent, child = (str(live.seeder.one(
        "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
        " timezone, owns_statuses) VALUES (:n, 'active', 'manual', :c,"
        " CAST(:o AS uuid), 'Asia/Kolkata', true) RETURNING id",
        n=_name(), c=LEAD, o=live.org)) for _ in range(2))
    live.seeder.one("UPDATE pm_projects SET parent_project_id = CAST(:p AS uuid)"
                    " WHERE id = CAST(:i AS uuid) RETURNING id", p=parent, i=child)
    d._grant(live.seeder, child, f"group:{groups['h'][0]}")
    d._grant(live.seeder, parent, f"group:{groups['p'][0]}")
    yield SimpleNamespace(h=groups["h"][0], p=groups["p"][0], parent=parent, child=child)
    with live.admin.begin() as c:
        for _slug, gid in groups.values():
            c.execute(text("DELETE FROM org_group WHERE id = CAST(:g AS uuid)"), {"g": gid})


@pytest.mark.parametrize("path", ("/projects/tree", "/projects/nodes"))
async def test_r8_a_team_value_names_no_hidden_parent(live, two_teams, path) -> None:  # noqa: F811
    """The child is a top of team H for each member. Only a member who cannot
    read the parent gets the flag and no id. The same for the archive root."""
    t = two_teams

    async def child_of(who: str, slug: str) -> tuple[dict[str, Any], str]:
        r = await _as(live, who, "GET", f"{path}?team={slug}")
        assert r.status_code == 200, r.text
        rows = r.json()["rows"]
        assert slug != t.h or [row["id"] for row in rows] == [t.child], (who, rows)
        found = _find(rows, t.child)
        assert found is not None
        return found, r.text

    for filed in (False, True):
        if filed:
            with live.admin.begin() as c:
                c.execute(text(
                    "UPDATE pm_projects SET archived_at = now(), archived_root_id ="
                    " CAST(:r AS uuid) WHERE id = CAST(:i AS uuid)"),
                    {"r": t.parent, "i": t.child})
        row, body = await child_of(OUTSIDER, t.h)
        assert (row["parent_project_id"], row["parent_hidden"]) == (None, True)
        assert (row["archived_root_id"], row["archived_root_hidden"]) == (None, filed)
        assert t.parent not in body
        # The control: a member who reads the parent through the OTHER team.
        for slug in (t.h, t.p):
            row, _body = await child_of(VIEWER, slug)
            assert (row["parent_project_id"], row["parent_hidden"]) == (t.parent, False)
            assert (row["archived_root_id"], row["archived_root_hidden"]) == (
                t.parent if filed else None, False)
    other = await _as(live, OUTSIDER, "GET", f"{path}?team={t.p}")
    assert other.status_code == 404 and t.parent not in other.text


#: Each vocabulary kind: its list path, the column that names a row, the
#: table, and the body of a create.
VOCAB = {
    "types": ("pm_task_types", lambda n: {"name": n}),
    "tags": ("pm_tags", lambda n: {"name": n}),
    "fields": ("pm_custom_fields", lambda n: {"name": n, "field_type": "text"}),
}


def _vocab_row(wld: Any, kind: str, name: str, project: str | None) -> str:
    """One row of *project*, or an organization-wide row, by the superuser."""
    table = VOCAB[kind][0]
    extra = {"types": ("", ""), "tags": (", created_by", ", :c"),
             "fields": (", created_by, field_key, field_type", ", :c, :k, 'text'")}[kind]
    params = {"n": name, "p": project, "o": wld.org}
    if kind != "types":
        params["c"] = LEAD
    if kind == "fields":
        params["k"] = name.replace(" ", "_")
    return str(wld.seeder.one(
        f"INSERT INTO {table} (name, project_id, organization_id{extra[0]})"
        f" VALUES (:n, CAST(:p AS uuid), CAST(:o AS uuid){extra[1]}) RETURNING id", **params))


@pytest.mark.parametrize("kind", sorted(VOCAB))
async def test_r8_hp3a_no_vocabulary_body_names_the_hidden_owner(live, kind) -> None:  # noqa: F811
    """A6 and the direct writes of A7. One name exists at the hidden root and
    at the organization, so the list holds the root's row and not the shared
    one (D-PM-16). The two null ids differ by the flag."""
    space = _private(live, _name())
    child = _child(live, space)
    both, ours, shared = _name(), _name(), _name()
    at_root = _vocab_row(live, kind, both, space)
    only_root = _vocab_row(live, kind, ours, space)
    _vocab_row(live, kind, both, None)
    org_row = _vocab_row(live, kind, shared, None)

    path = f"/projects/nodes/{child}/{kind}"
    listed = await _as(live, OUTSIDER, "GET", path)
    assert listed.status_code == 200, listed.text
    rows = {r["id"]: r for r in listed.json()["rows"]}
    for rid in (at_root, only_root):
        assert (rows[rid]["project_id"], rows[rid]["owner_hidden"]) == (None, True)
    assert (rows[org_row]["project_id"], rows[org_row]["owner_hidden"]) == (None, False)
    assert [r["id"] for r in rows.values() if r["name"] == both] == [at_root]
    made = await _as(live, OUTSIDER, "POST", path, VOCAB[kind][1](_name()))
    assert made.status_code == 201, made.text
    assert (made.json()["project_id"], made.json()["owner_hidden"]) == (None, True)
    for body in (listed.text, made.text):
        assert space not in body, f"the {kind} body names the hidden root"
    # The direct writes stay 404, and the row stays.
    for method, body in (("PATCH", {"name": _name()}), ("DELETE", None)):
        r = await _as(live, OUTSIDER, method, f"/projects/{kind}/{only_root}", body)
        assert r.status_code == 404 and space not in r.text, (method, r.text)
    # The control: the lead sees the root, so the ids stay.
    lead = {r["id"]: r for r in (await _as(live, LEAD, "GET", path)).json()["rows"]}
    assert (lead[only_root]["project_id"], lead[only_root]["owner_hidden"]) == (space, False)
    assert (lead[org_row]["project_id"], lead[org_row]["owner_hidden"]) == (None, False)
    theirs = (await _as(live, LEAD, "POST", path, VOCAB[kind][1](_name()))).json()
    assert (theirs["project_id"], theirs["owner_hidden"]) == (space, False)


async def test_r8_hp3a_a_task_still_uses_the_type_of_a_hidden_root(live) -> None:  # noqa: F811
    """A7. The mask changes no use: a task takes the type, and it stays."""
    space = _private(live, _name())
    _lane(live, space)
    child = _inheriting(live, space)
    kind = _vocab_row(live, "types", _name(), space)
    made = await _as(live, OUTSIDER, "POST", "/projects/tasks",
                     {"title": _name(), "project_id": child, "type_id": kind})
    assert made.status_code == 201, made.text
    assert made.json()["type_id"] == kind


async def test_r8_hp3a_the_chat_refuses_an_edit_before_its_card(live, monkeypatch) -> None:  # noqa: F811
    """A7, through the real gateway: no card, no write, and no "organization"."""
    from skill_projects import guarded as G
    from skill_projects import writes as W

    space = _private(live, _name())
    child = _child(live, space)
    names = {kind: _name() for kind in VOCAB}
    for kind, name in names.items():
        _vocab_row(live, kind, name, space)
    second = _name()
    _vocab_row(live, "tags", second, space)
    asked = approve(monkeypatch)
    for act in (
        lambda: W.update_type(child, names["types"], name="x"),
        lambda: W.update_tag(child, names["tags"], name="x"),
        lambda: W.update_field(child, names["fields"], name="x"),
        lambda: G.delete_type(child, names["types"]),
        lambda: G.delete_tag(child, names["tags"]),
        lambda: G.delete_field(child, names["fields"]),
        lambda: G.merge_tags(child, names["tags"], second),
    ):
        out = await _chat(live, monkeypatch, OUTSIDER, act)
        assert "belongs to a space or project that is not visible to you" in out, out
        assert "organization" not in out.lower() and space not in out, out
    assert asked == []


async def test_r8_hp3a_a_pin_that_leaves_out_the_root_masks_it(live) -> None:  # noqa: F811
    """An outside agent of LEAD, pinned to the child. LEAD sees the root, and
    the agent does not (``core._narrow_for_agent``). So each mask binds the
    agent, by the one predicate."""
    import httpx
    from acb_auth import AgentScope, UserContext, UserRole, build_access, get_current_user
    from acb_common.db import bind_tenant
    from fastapi import FastAPI
    from gateway.routes.projects import router as projects_router

    space = _private(live, _name())
    child = _child(live, space)
    kind = _vocab_row(live, "types", _name(), space)
    await _archive(live, space)
    pinned: dict[str, Any] = {}

    async def _caller() -> Any:
        bind_tenant(live.org)
        return UserContext(
            email=LEAD, role=UserRole.EMPLOYEE, access=build_access(["feature:projects"]),
            organization_id=live.org, **pinned)

    app = FastAPI()
    app.include_router(projects_router)
    app.dependency_overrides[get_current_user] = _caller

    async def read(path: str) -> Any:
        async def go() -> Any:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://pinned.test") as client:
                return await client.get(path)
        r = await d.tw._in_scope(live, go)
        assert r.status_code == 200, (path, r.text)
        return r

    paths = (f"/projects/nodes/{child}", f"/projects/nodes/{child}/types",
             f"/projects/nodes/{child}/vocabulary/reach")
    node, types, reach = [await read(p) for p in paths]
    row = next(r for r in types.json()["rows"] if r["id"] == kind)
    # The control: the same member with no pin keeps each id.
    assert node.json()["archived_root_id"] == space and row["project_id"] == space
    assert reach.json()["root_id"] == space and reach.json()["root_hidden"] is False

    pinned["agent"] = AgentScope(connection_id=str(uuid.uuid4()), pinned_projects=(child,))
    node, types, reach = [await read(p) for p in paths]
    row = next(r for r in types.json()["rows"] if r["id"] == kind)
    assert node.json()["archived_root_hidden"] is True and node.json()["parent_hidden"] is True
    assert (row["project_id"], row["owner_hidden"]) == (None, True)
    assert reach.json()["root_id"] is None and reach.json()["root_hidden"] is True
    assert reach.json()["root_name"] is None
    for r in (node, types, reach):
        assert space not in r.text
