"""Task 3852, slice 1 — the consumers read ``parent_hidden``, database-free.

``project_management_app.md`` §14.9 rule 4: a hidden space is never named.
Today the gateway sends the raw ``parent_project_id`` of a node whose parent
the member cannot see. Slice 2 (task 3885) sends ``null`` there. Each
consumer below read "a parent id on a top row" as "my parent is hidden", so
each now reads the flag that the gateway sends on every node.

The node of slice 2 is the shape under test here:
``{"parent_project_id": None, "parent_hidden": True}``. Each test fails on
the code before this change (the red-before of the report). An old gateway
sends no flag, and the parent id still decides, so each old test stays.

The R8 half (the flag and the move guard on a real database) is
``test_hidden_parent_flag_r8.py``.
"""

from __future__ import annotations

from typing import Any, ClassVar

import pytest

pytest.importorskip("skill_projects", reason="skill-projects not installed")

import skill_projects
from skill_projects import guarded as G
from skill_projects import reads as R
from skill_projects import writes as W

from tests.unit import test_mcp_edge_projects as ep
from tests.unit._projects_agent_fakes import approve, fake_gateway, writes
from tests.unit.test_mcp_edge_projects import edge, redis_fake  # noqa: F401 — the fixtures

CHILD = "3f8fad5b-d9cb-469f-a165-70867728950e"
SIBLING = "4f8fad5b-d9cb-469f-a165-70867728950e"
SPACE = "5f8fad5b-d9cb-469f-a165-70867728950e"
HIDDEN_FOLDER = ep._uuid(7001)
UNDER_HIDDEN = ep._uuid(7002)

#: The shape of slice 2: no id for the parent, and the flag.
SLICE_TWO = {"parent_project_id": None, "parent_hidden": True}


# ═══════════════════════════════════════════════════════════════════════════
# The MCP edge: the two sites
# ═══════════════════════════════════════════════════════════════════════════


class TestTheEdge:
    async def test_a_folder_under_a_hidden_parent_lets_the_gateway_decide(self, edge):  # noqa: F811
        """``_check_parent_level``. Before: no id above the folder raised
        TEXT_BUSY, so the agent could make no project in the folder."""
        edge.gateway.nodes[HIDDEN_FOLDER] = ep._node(HIDDEN_FOLDER, "folder", None,
                                                     parent_hidden=True)
        result = await ep._tool("create_project", {"name": "x", "level": "project",
                                                   "parent_id": HIDDEN_FOLDER})
        assert result["isError"] is False, result
        assert [(r.method, r.path) for r in edge.gateway.requests][:2] == [
            ("GET", f"/projects/nodes/{HIDDEN_FOLDER}"), ("POST", "/projects/nodes")]

    async def test_a_folder_with_no_parent_and_no_flag_is_still_busy(self, edge):  # noqa: F811
        """A folder never sits at the top. With no flag, the edge does not guess."""
        edge.gateway.nodes[HIDDEN_FOLDER] = ep._node(HIDDEN_FOLDER, "folder", None)
        result = await ep._tool("create_project", {"name": "x", "level": "project",
                                                   "parent_id": HIDDEN_FOLDER})
        assert ep._text(result) == ep.tools.TEXT_BUSY
        assert ep._writes(edge.gateway) == []

    async def test_a_project_under_a_hidden_parent_is_not_a_space(self, edge):  # noqa: F811
        """``_check_destination``. Before: a null parent id read as a space,
        and the move was refused with TEXT_MOVE_INTO_SPACE."""
        edge.gateway.nodes[UNDER_HIDDEN] = ep._node(UNDER_HIDDEN, "project", None,
                                                    parent_hidden=True)
        result = await ep._tool("preview_move_tasks", ep._move_args(
            destination_project_id=UNDER_HIDDEN))
        assert result["isError"] is False, result
        assert [(r.method, r.path) for r in edge.gateway.requests] == [
            ("GET", f"/projects/nodes/{UNDER_HIDDEN}"), ("POST", "/projects/tasks/move/preview")]

    async def test_a_true_root_is_still_a_space(self, edge):  # noqa: F811
        edge.gateway.nodes[UNDER_HIDDEN] = ep._node(UNDER_HIDDEN, "project", None,
                                                    parent_hidden=False)
        result = await ep._tool("preview_move_tasks", ep._move_args(
            destination_project_id=UNDER_HIDDEN))
        assert ep._text(result) == ep.tools.TEXT_MOVE_INTO_SPACE
        assert ep._writes(edge.gateway) == []


# ═══════════════════════════════════════════════════════════════════════════
# The chat: move_project, the null hazard
# ═══════════════════════════════════════════════════════════════════════════


def _gateway(node: dict[str, Any], tree: dict[str, Any]):
    def answer(call: dict) -> Any:
        path, method = call["path"], call["method"]
        if path == f"/projects/nodes/{CHILD}":
            return node
        if path == "/projects/tree":
            return tree
        if method == "POST":
            return {"id": CHILD, **(call["json"] or {})}
        return {"rows": [], "total": 0}

    return answer


def _hidden_tree() -> dict[str, Any]:
    """Slice 2's tree: the child draws at the top with no parent id."""
    return {"rows": [
        {"id": SPACE, "name": "Sales", "parent_project_id": None, "parent_hidden": False,
         "position": 100.0, "children": []},
        {"id": CHILD, "name": "Granted", **SLICE_TWO, "position": 200.0, "children": []},
    ]}


class TestTheChatMove:
    async def test_a_reorder_under_a_hidden_parent_posts_no_null_move(self, monkeypatch):
        """``_move_target``. Before: the current parent was null, so the
        reorder planned at the top and posted ``parent_project_id: null``,
        which ``move_node`` reads as a real re-parent to the top level."""
        asked = approve(monkeypatch)
        node = {"id": CHILD, "name": "Granted", **SLICE_TWO}
        calls = fake_gateway(monkeypatch, _gateway(node, _hidden_tree()))
        out = await skill_projects.move_project(CHILD, place="first")
        assert out == G.HIDDEN_PARENT_REFUSAL
        assert asked == [] and writes(calls) == []

    async def test_to_top_level_under_a_hidden_parent_is_refused_before_the_card(
            self, monkeypatch):
        """Before: a null parent id read as "already a space"."""
        asked = approve(monkeypatch)
        node = {"id": CHILD, "name": "Granted", **SLICE_TWO}
        calls = fake_gateway(monkeypatch, _gateway(node, _hidden_tree()))
        out = await skill_projects.move_project(CHILD, to_top_level=True)
        assert out == G.HIDDEN_PARENT_REFUSAL
        assert asked == [] and writes(calls) == []

    async def test_a_true_root_reorder_never_ranks_against_the_hidden_one(self, monkeypatch):
        """``_plan_place``. Before: the hidden one was a true-root sibling, so
        a spread posted ``parent_project_id: null`` for it."""
        approve(monkeypatch)
        tree = {"rows": [
            {"id": SPACE, "name": "Sales", "parent_project_id": None, "position": None,
             "children": []},
            {"id": SIBLING, "name": "Ops", "parent_project_id": None, "position": None,
             "children": []},
            {"id": CHILD, "name": "Granted", **SLICE_TWO, "position": None, "children": []},
        ]}

        def answer(call: dict) -> Any:
            if call["path"] == f"/projects/nodes/{SIBLING}":
                return {"id": SIBLING, "name": "Ops", "parent_project_id": None,
                        "parent_hidden": False}
            if call["path"] == "/projects/tree":
                return tree
            return {"id": SIBLING}

        calls = fake_gateway(monkeypatch, answer)
        await skill_projects.move_project(SIBLING, place="first")
        moved = [c["path"] for c in writes(calls)]
        assert f"/projects/nodes/{CHILD}/move" not in moved
        assert moved == [f"/projects/nodes/{SPACE}/move", f"/projects/nodes/{SIBLING}/move"]

    async def test_a_true_root_moves_to_a_parent_as_before(self, monkeypatch):
        """No regression: a node with a visible parent and no flag moves."""
        approve(monkeypatch)
        node = {"id": CHILD, "name": "Granted", "parent_project_id": SPACE,
                "parent_hidden": False}
        calls = fake_gateway(monkeypatch, _gateway(node, {"rows": [
            {"id": SPACE, "name": "Sales", "parent_project_id": None, "position": None,
             "children": [{"id": CHILD, "name": "Granted", "parent_project_id": SPACE,
                           "position": None, "children": []}]}]}))
        await skill_projects.move_project(CHILD, to_top_level=True)
        assert [c["json"] for c in writes(calls)] == [{"parent_project_id": None}]


# ═══════════════════════════════════════════════════════════════════════════
# The chat: the other readers of a root
# ═══════════════════════════════════════════════════════════════════════════


class TestTheChatRootReaders:
    def test_is_root(self):
        assert R.is_root({"parent_project_id": None}) is True
        assert R.is_root({"parent_project_id": None, "parent_hidden": False}) is True
        assert R.is_root(SLICE_TWO) is False
        assert R.is_root({"parent_project_id": SPACE}) is False

    def test_a_top_row_under_a_hidden_parent_is_not_a_team_space(self):
        """``writes.is_team_space``. Before: True, so a task was refused."""
        assert W.is_team_space({"kind": "project", **SLICE_TWO}) is False
        assert W.is_team_space({"kind": "project", "parent_project_id": None}) is True

    def test_my_tasks_reads_the_flag(self):
        """``skill_my_tasks.core._is_team_space``. Before: True."""
        pytest.importorskip("skill_my_tasks", reason="skill-my-tasks not installed")
        from skill_my_tasks.core import _is_team_space

        assert _is_team_space({"kind": "project", **SLICE_TWO}) is False
        assert _is_team_space({"kind": "project", "parent_project_id": None}) is True

    def test_the_level_rules_bind_a_node_under_a_hidden_parent(self):
        """``writes._level_refusal``. Before: "" (a root), so the icon card showed."""
        assert W._level_refusal({"name": "Granted", **SLICE_TWO}, {"icon": "rocket"})
        assert W._level_refusal({"name": "Sales", "parent_project_id": None},
                                {"icon": "rocket"}) == ""

    async def test_the_walk_to_the_space_names_no_space(self, monkeypatch):
        """``writes._root_of``. Before: it returned the node itself as the root."""
        fake_gateway(monkeypatch, lambda call: {})
        space = await W._space_of(CHILD, {"id": CHILD, "name": "Granted", **SLICE_TWO})
        assert space.name is None and space.words == W.HIDDEN_SPACE
        # Task 6656. The required-field refusal reads this flag, also when the
        # reach read gave no answer, as here.
        assert space.hidden is True

    async def test_the_last_grant_clause_is_for_a_true_root(self):
        """``guarded._revoke_warnings``. Before: a null parent read as a top project."""
        row = {"id": "g1", "yours": False}
        hidden = await G._revoke_warnings({"id": CHILD, **SLICE_TWO}, row, {"rows": [row]})
        assert G.LAST_GRANT_CLAUSE not in hidden
        root = await G._revoke_warnings({"id": SPACE, "parent_project_id": None}, row,
                                        {"rows": [row]})
        assert G.LAST_GRANT_CLAUSE in root

    async def test_the_tree_calls_a_top_row_under_a_hidden_parent_a_project(self, monkeypatch):
        """``reads.projects_tree``. Before: it read as a space."""
        fake_gateway(monkeypatch, lambda call: {"total": 1, "rows": [
            {"id": CHILD, "name": "Granted", "kind": "project", **SLICE_TWO,
             "children": []}]})
        out = await skill_projects.projects_tree()
        assert "[project]" in out and "[space]" not in out

    async def test_a_create_at_the_top_finds_no_twin_under_a_hidden_parent(self, monkeypatch):
        """``writes._same_name_sibling`` (task 3885). A node under a hidden parent
        has no parent id now. Before the skip, it read as a top-level twin of a
        new space with its name, and the create stopped on a false twin."""
        fake_gateway(monkeypatch, lambda call: {"total": 2, "rows": [
            {"id": CHILD, "name": "Granted", "kind": "project", **SLICE_TWO,
             "children": []},
            {"id": SPACE, "name": "Sales", "kind": "project",
             "parent_project_id": None, "parent_hidden": False, "children": []}]})
        assert await W._same_name_sibling("granted", None) is None
        twin = await W._same_name_sibling("sales", None)
        assert twin is not None and twin["id"] == SPACE


class TestTheGatewayHidesTheId:
    """Task 3885, slice 2: the gateway sends no id of a hidden parent. The R8
    file runs the real routes. These pin the one seam with a fake read."""

    @staticmethod
    def _reads(monkeypatch, seen: set[str]) -> list[set[str]]:
        from gateway.routes.projects import tree

        asked: list[set[str]] = []

        async def fake(db, vis, ids):
            ids = {str(i) for i in ids if i}
            asked.append(ids)
            return ids & seen

        monkeypatch.setattr(tree, "visible_parent_ids", fake)
        return asked

    async def test_a_hidden_parent_id_goes_null_and_a_seen_one_stays(self, monkeypatch):
        from gateway.routes.projects.tree import attach_parent_hidden

        self._reads(monkeypatch, {SPACE})
        hidden = {"id": "n1", "parent_project_id": CHILD}
        seen = {"id": "n2", "parent_project_id": SPACE}
        root = {"id": "n3", "parent_project_id": None}
        await attach_parent_hidden(None, None, [hidden, seen, root])
        assert hidden == {"id": "n1", "parent_project_id": None, "parent_hidden": True,
                          "archived_root_hidden": False}
        assert seen["parent_project_id"] == SPACE and seen["parent_hidden"] is False
        assert root["parent_project_id"] is None and root["parent_hidden"] is False

    async def test_a_known_parent_needs_no_read_and_keeps_its_id(self, monkeypatch):
        from gateway.routes.projects.tree import attach_parent_hidden

        asked = self._reads(monkeypatch, set())
        node = {"id": "n1", "parent_project_id": CHILD}
        await attach_parent_hidden(None, None, [node], known=[CHILD])
        assert node["parent_project_id"] == CHILD and node["parent_hidden"] is False
        assert asked == [set()]

    async def test_the_412_body_names_no_hidden_parent(self, monkeypatch):
        """``tree.require_node_precondition``: the ``current`` row of a 412."""
        from fastapi import HTTPException
        from gateway.routes.projects import tree

        self._reads(monkeypatch, set())

        def stale(row, if_match, current):
            raise HTTPException(status_code=412, detail={"current": current})

        monkeypatch.setattr(tree, "require_precondition", stale)
        monkeypatch.setattr(tree, "row_to_dict",
                            lambda row, model: {"id": "n1", "parent_project_id": CHILD})
        with pytest.raises(HTTPException) as caught:
            await tree.require_node_precondition(None, None, object(), "W/\"x\"")
        assert caught.value.status_code == 412
        assert caught.value.detail["current"] == {
            "id": "n1", "parent_project_id": None, "parent_hidden": True,
            "archived_root_hidden": False}

    async def test_the_two_flags_of_a_node_are_independent(self, monkeypatch):
        """Task 6484. One read asks for both ids. A visible parent under a
        hidden archive root, the reverse, and a node that filed itself."""
        from gateway.routes.projects.tree import attach_parent_hidden

        asked = self._reads(monkeypatch, {SPACE})
        root_gone = {"id": "n1", "parent_project_id": SPACE, "archived_root_id": CHILD}
        parent_gone = {"id": "n2", "parent_project_id": SIBLING, "archived_root_id": SPACE}
        itself = {"id": "n3", "parent_project_id": None, "archived_root_id": "n3"}
        await attach_parent_hidden(None, None, [root_gone, parent_gone, itself])
        assert asked == [{SPACE, CHILD, SIBLING}], "a node that filed itself needs no read"
        assert root_gone == {"id": "n1", "parent_project_id": SPACE, "parent_hidden": False,
                             "archived_root_id": None, "archived_root_hidden": True}
        assert parent_gone == {"id": "n2", "parent_project_id": None, "parent_hidden": True,
                               "archived_root_id": SPACE, "archived_root_hidden": False}
        assert (itself["archived_root_id"], itself["archived_root_hidden"]) == ("n3", False)

    async def test_a_write_that_passes_reads_no_visibility(self, monkeypatch):
        from gateway.routes.projects import tree

        asked = self._reads(monkeypatch, set())
        monkeypatch.setattr(tree, "require_precondition", lambda row, if_match, current: None)
        monkeypatch.setattr(tree, "row_to_dict", lambda row, model: {"id": "n1"})
        await tree.require_node_precondition(None, None, object(), None)
        assert asked == []


class TestTheHiddenArchiveRoot:
    """Task 6484 (row HP-3a): the chat half of A3 and A5."""

    def test_the_chat_says_the_words_of_the_route(self):
        from gateway.routes.projects.tree import HIDDEN_ARCHIVE_ROOT_REFUSED

        said = HIDDEN_ARCHIVE_ROOT_REFUSED.replace(
            "that you cannot open", "that is not visible to you")
        assert said == G.HIDDEN_ARCHIVE_REFUSAL

    async def test_unarchive_refuses_before_the_card_and_posts_nothing(self, monkeypatch):
        asked = approve(monkeypatch)
        node = {"id": CHILD, "name": "Granted", **SLICE_TWO, "archived_at": "2026-12-01",
                "archived_root_id": None, "archived_root_hidden": True}
        calls = fake_gateway(monkeypatch, _gateway(node, _hidden_tree()))
        assert await skill_projects.unarchive_project(CHILD) == G.HIDDEN_ARCHIVE_REFUSAL
        assert asked == [] and writes(calls) == []

    async def test_a_null_root_with_no_flag_is_no_hidden_root(self, monkeypatch):
        """The foreign key is SET NULL, so a null id alone means that the
        root is gone. The card shows, and the route decides."""
        asked = approve(monkeypatch)
        node = {"id": CHILD, "name": "Granted", "parent_project_id": None,
                "archived_at": "2026-12-01", "archived_root_id": None,
                "archived_root_hidden": False}
        calls = fake_gateway(monkeypatch, _gateway(node, _hidden_tree()))
        await skill_projects.unarchive_project(CHILD)
        assert len(asked) == 1
        assert [c["path"] for c in writes(calls)] == [f"/projects/nodes/{CHILD}/unarchive"]


class TestTheHiddenOwner:
    """Task 6484 (row HP-3a, A7): a row of a hidden root is not org-wide."""

    HIDDEN: ClassVar[dict[str, Any]] = {"name": "Bug", "project_id": None, "owner_hidden": True}
    ORG: ClassVar[dict[str, Any]] = {"name": "Bug", "project_id": None, "owner_hidden": False}
    OLD_ORG: ClassVar[dict[str, Any]] = {"name": "Bug", "project_id": None}
    OURS: ClassVar[dict[str, Any]] = {"name": "Bug", "project_id": SPACE, "owner_hidden": False}

    def test_the_two_null_owners_differ_by_the_flag(self):
        rows = [self.HIDDEN, self.ORG, self.OLD_ORG, self.OURS]
        assert [W._org_wide(r) for r in rows] == [False, True, True, False]
        assert W._local(rows) == [self.HIDDEN, self.OURS]
        assert [bool(W.owner_refusal(r)) for r in rows] == [True, False, False, False]
        assert "organization" not in W.owner_refusal(self.HIDDEN).lower()

    def test_a_batch_create_calls_it_a_row_that_exists_here(self):
        from skill_projects import forms as F

        spec = F.TYPE_KIND
        assert "exists here already" in F._vocab_exists(spec, [self.HIDDEN], "bug")
        assert "organization-wide" in F._vocab_exists(spec, [self.ORG], "bug")

    async def test_the_vocabulary_read_names_no_organization_scope(self, monkeypatch):
        def answer(call: dict) -> Any:
            if call["path"].endswith("/types"):
                return {"rows": [{"id": "t1", **self.HIDDEN}, {"id": "t2", **self.ORG}]}
            return {"rows": [], "total": 0}

        fake_gateway(monkeypatch, answer)
        lines = (await skill_projects.vocabulary(CHILD)).splitlines()
        hidden = next(line for line in lines if "t1" in line)
        assert "org-wide" not in hidden and "a space or project that is not visible to you" in hidden
        assert "org-wide" in next(line for line in lines if "t2" in line)
