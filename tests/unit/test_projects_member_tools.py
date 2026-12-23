"""WS-64 PJM-2: the roles of a project member in the chat, with no database.

Spec: ``project-docs/specs/one_projects_app.md`` §9g.3 rule 7, D-OP-9, D-OP-18.
Each write is one class C card. The route decides.

**The mutations (R7).** Each names the test that it turns red.

* C1. ``guarded.py`` ``grant_access``: sends no role.
  ``test_a_new_admin_gets_one_card_that_says_the_role``.
* C2. ``guarded.py`` ``_role_or_refusal``: no ``admins`` test.
  ``test_a_role_with_members_off_makes_no_card``.
* C3. ``guarded.py`` ``grant_access``: no ``_change_role`` call.
  ``test_a_held_grant_changes_its_role_behind_a_card``.
* C4. ``writes.py`` ``status_edit_refusal``: ignores ``switch``.
  ``test_a_switch_of_the_status_set_reads_may_switch``.
* C5. ``guarded.py`` ``_may_join``: no ``my_role`` and no open test.
  ``test_me_joins_an_open_project_and_no_other``.
* C6. ``guarded.py`` ``revoke_access``: a refusal stops each caller.
  ``test_me_leaves_a_project``.
* C7. ``guarded.py`` ``grant_access``: the card names a role only when one is sent.
  ``test_a_new_member_card_says_what_a_member_can_do``.
* C8. ``guarded.py`` ``_change_role``: no ``_stays_admin`` answer.
  ``test_a_person_who_stays_an_admin_gets_no_card``.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("skill_projects", reason="skill-projects not installed")

import skill_projects

from tests.unit._projects_agent_fakes import approve, deny, fake_gateway, writes
from tests.unit.test_projects_grant_tools import GRANT, LAUNCH, PARENT, PID

MEMBERS: dict[str, Any] = {
    "members_on": True, "may_write": True, "open_here": None, "open_above": None,
    "admins": [{"address": "asha@acme.test", "name": "Asha Rao"}],
    "rows": [
        {"grant_id": GRANT, "subject": "riya@acme.test", "name": "Riya", "kind": "person",
         "role": "member", "lead": False, "source": None},
        {"grant_id": None, "subject": "asha@acme.test", "name": "Asha Rao", "kind": "person",
         "role": "admin", "lead": False, "source": {"id": None, "name": None, "hidden": True}},
    ],
}


def _gateway(monkeypatch, *, on: bool = True, members: dict[str, Any] | None = None):
    def answer(call: dict) -> Any:
        path, method = call["path"], call["method"]
        if path == f"/projects/nodes/{PID}":
            return LAUNCH
        if path == f"/projects/nodes/{PARENT}":
            return {"id": PARENT, "name": "Product", "parent_project_id": None}
        if path == f"/projects/nodes/{PID}/members":
            return members or MEMBERS
        if path == f"/projects/nodes/{PID}/grants" and method == "GET":
            out: dict[str, Any] = {"rows": [
                {"id": GRANT, "project_id": PID, "subject": "riya@acme.test",
                 **({"role": None} if on else {})}]}
            return {**out, "admins": MEMBERS["admins"]} if on else out
        return {"id": GRANT, "subject": "x"}

    return fake_gateway(monkeypatch, answer)


async def test_a_new_admin_gets_one_card_that_says_the_role(monkeypatch) -> None:
    asked, calls = approve(monkeypatch), _gateway(monkeypatch)
    out = await skill_projects.grant_access(PID, "sam@acme.test", "admin")
    assert len(asked) == 1 and "Project admin" in str(asked[0]) and "add and remove" in str(asked[0])
    assert [c["json"] for c in writes(calls)] == [{"subject": "sam@acme.test", "role": "admin"}]
    assert "can now see" in out


async def test_a_held_grant_changes_its_role_behind_a_card(monkeypatch) -> None:
    asked, calls = approve(monkeypatch), _gateway(monkeypatch)
    out = await skill_projects.grant_access(PID, "riya@acme.test", "admin")
    assert len(asked) == 1 and "Change the role" in str(asked[0])
    assert [c["json"] for c in writes(calls)] == [{"subject": "riya@acme.test", "role": "admin"}]
    assert "is now a project admin" in out
    # The role that they have now needs no card.
    asked, calls = approve(monkeypatch), _gateway(monkeypatch)
    out = await skill_projects.grant_access(PID, "riya@acme.test", "member")
    assert not asked and not writes(calls) and "Nothing changed" in out


async def test_a_declined_card_writes_nothing(monkeypatch) -> None:
    deny(monkeypatch)
    calls = _gateway(monkeypatch)
    await skill_projects.grant_access(PID, "riya@acme.test", "admin")
    assert writes(calls) == []


async def test_a_role_with_members_off_makes_no_card(monkeypatch) -> None:
    asked, calls = approve(monkeypatch), _gateway(monkeypatch, on=False)
    out = await skill_projects.grant_access(PID, "sam@acme.test", "admin")
    assert out.startswith("Refused:") and "not on" in out
    assert not asked and not writes(calls)


@pytest.mark.parametrize(("subject", "role"), [("org", "admin"), ("sam@acme.test", "boss")])
async def test_a_bad_role_makes_no_card(monkeypatch, subject: str, role: str) -> None:
    asked, calls = approve(monkeypatch), _gateway(monkeypatch)
    out = await skill_projects.grant_access(PID, subject, role)
    assert out.startswith("Refused:") and not asked and not writes(calls)


async def test_project_access_says_the_roles_and_who_to_ask(monkeypatch) -> None:
    _gateway(monkeypatch, members={**MEMBERS, "may_write": False})
    out = await skill_projects.project_access(PID)
    assert "«Riya» («riya@acme.test») · member · grant_id" in out
    assert "project admin · from a space hidden from you" in out
    assert "Only the members can see it." in out
    assert "The project admins are: «Asha Rao»." in out
    # With members off, the read is the read of before.
    calls = _gateway(monkeypatch, on=False)
    assert "Access to «Launch» (1 grants):" in await skill_projects.project_access(PID)
    assert not [c for c in calls if c["path"].endswith("/members")]


async def test_a_new_member_card_says_what_a_member_can_do(monkeypatch) -> None:
    """A grant with no role makes a member, so the card names the rights."""
    asked, calls = approve(monkeypatch), _gateway(monkeypatch)
    await skill_projects.grant_access(PID, "sam@acme.test")
    assert "Member" in str(asked[0]) and "move and delete any task" in str(asked[0])
    assert [c["json"] for c in writes(calls)] == [{"subject": "sam@acme.test"}]
    # The company makes nobody a member, and with members off there is no role.
    for subject, on in (("org", True), ("sam@acme.test", False)):
        asked = approve(monkeypatch)
        _gateway(monkeypatch, on=on)
        await skill_projects.grant_access(PID, subject)
        assert "delete any task" not in str(asked[0])


def _own_admin(monkeypatch, *rows: dict[str, Any]) -> list[dict]:
    """Riya has an admin grant here, and the members read gives *rows*."""
    def answer(call: dict) -> Any:
        path, method = call["path"], call["method"]
        if path == f"/projects/nodes/{PID}":
            return {**LAUNCH, "can_write_grants": True}
        if path == f"/projects/nodes/{PID}/members":
            return {**MEMBERS, "rows": list(rows)}
        if path == f"/projects/nodes/{PID}/grants" and method == "GET":
            return {"rows": [{"id": GRANT, "project_id": PID, "subject": "riya@acme.test",
                              "role": "admin", "yours": True}], "admins": []}
        return {"id": GRANT, "name": "Product", "parent_project_id": None}

    return fake_gateway(monkeypatch, answer)


@pytest.mark.parametrize(("stays", "word"), [
    ("lead", "Choose another lead"), ("above", "project above it"), ("group", "Change the group"),
])
async def test_a_person_who_stays_an_admin_gets_no_card(monkeypatch, stays, word) -> None:
    asked = approve(monkeypatch)
    # The row of the grant here, as `members.stays_admin` marks it (R8:
    # `test_the_read_says_who_stays_an_admin`).
    calls = _own_admin(monkeypatch, {"subject": "riya@acme.test", "role": "admin",
                                     "grant_id": GRANT, "stays_admin": stays})
    out = await skill_projects.grant_access(PID, "riya@acme.test", "member")
    assert word in out and "Nothing changed" in out and not asked and not writes(calls)


async def test_a_lower_role_says_what_goes(monkeypatch) -> None:
    for last, said in ((True, True), (False, False)):
        asked = approve(monkeypatch)
        _own_admin(monkeypatch, {"subject": "riya@acme.test", "role": "admin",
                                 "grant_id": GRANT, "stays_admin": None, "last_admin": last})
        await skill_projects.grant_access(PID, "riya@acme.test", "member")
        card = str(asked[0])
        assert "no longer add or remove people" in card and "before Project admin" in card
        assert ("your own project admin role" in card) is said


async def test_a_revoke_of_your_own_admin_role_says_so(monkeypatch) -> None:
    for last, said in ((True, True), (False, False)):
        asked = approve(monkeypatch)
        _own_admin(monkeypatch, {"subject": "riya@acme.test", "role": "admin",
                                 "grant_id": GRANT, "last_admin": last})
        await skill_projects.revoke_access(PID, GRANT)
        assert ("your own project admin role" in str(asked[0])) is said


async def test_project_access_of_a_personal_project_lists_its_grants(monkeypatch) -> None:
    _gateway(monkeypatch, members={**MEMBERS, "personal": True, "rows": []})
    out = await skill_projects.project_access(PID)
    assert "nobody" not in out and GRANT in out


def test_a_switch_of_the_status_set_reads_may_switch() -> None:
    from skill_projects.writes import status_edit_refusal

    above = {"may_edit": False, "may_switch": True, "edit_refusal": "Ask a member."}
    assert status_edit_refusal(above, "Launch", switch=True) == ""
    assert "Ask a member." in status_edit_refusal(above, "Launch")
    # With members off there is no `may_switch`, and `may_edit` decides.
    dark = {"may_edit": False, "edit_refusal": "No."}
    assert status_edit_refusal(dark, "Launch", switch=True).startswith("Refused:")


WORDS = "Only a project admin can add or remove people."
VIEWER = "pm@fracktal.in"


def _closed_to_me(monkeypatch, members: dict[str, Any], rows: list[dict[str, Any]], **node: Any):
    """The member may not write grants, and the members read says the rest."""
    def answer(call: dict) -> Any:
        path, method = call["path"], call["method"]
        if path == f"/projects/nodes/{PID}":
            return {**LAUNCH, "can_write_grants": False, "grant_refusal": WORDS, **node}
        if path == f"/projects/nodes/{PARENT}":
            return {"id": PARENT, "name": "Product", "parent_project_id": None}
        if path == f"/projects/nodes/{PID}/members":
            return {**MEMBERS, "may_write": False, **members}
        if path == f"/projects/nodes/{PID}/grants" and method == "GET":
            return {"rows": rows, "admins": MEMBERS["admins"]}
        return {"id": GRANT, "subject": VIEWER}

    return fake_gateway(monkeypatch, answer, user=VIEWER)


async def test_me_joins_an_open_project_and_no_other(monkeypatch) -> None:
    asked = approve(monkeypatch)
    calls = _closed_to_me(monkeypatch, {"open_here": GRANT, "my_role": None}, [])
    out = await skill_projects.grant_access(PID, "me")
    assert len(asked) == 1 and [c["json"] for c in writes(calls)] == [{"subject": VIEWER}], out
    card = str(asked[0])
    assert "you join" in card and "access widens" not in card
    for members, subject, role in (
        ({"open_here": None, "my_role": None}, "me", ""),       # closed
        ({"open_here": GRANT, "my_role": None}, "me", "admin"),
        ({"open_here": GRANT, "my_role": None}, "sam@acme.test", ""),
    ):
        asked = approve(monkeypatch)
        calls = _closed_to_me(monkeypatch, members, [])
        out = await skill_projects.grant_access(PID, subject, role)
        assert out.startswith("Refused:") and WORDS in out
        assert not asked and not writes(calls)
    # In it already, through a group: no card, and the words say so.
    asked = approve(monkeypatch)
    calls = _closed_to_me(monkeypatch, {"open_here": None, "my_role": "member"}, [])
    out = await skill_projects.grant_access(PID, "me")
    assert "You are in" in out and not asked and not writes(calls)


async def test_an_admin_who_joins_gets_the_join_card(monkeypatch) -> None:
    """The server refuses an admin nothing, and the card is still a Join."""
    for members, joins in (
        ({"open_here": GRANT, "my_role": None}, True),
        ({"open_here": None, "my_role": None}, False),
    ):
        asked = approve(monkeypatch)
        calls = _closed_to_me(monkeypatch, members, [], can_write_grants=True)
        await skill_projects.grant_access(PID, "me")
        card = str(asked[0])
        assert [c["json"] for c in writes(calls)] == [{"subject": VIEWER}]
        assert ("you join" in card) is joins and ("access widens" in card) is not joins


async def test_me_leaves_a_project(monkeypatch) -> None:
    rows = [{"id": GRANT, "project_id": PID, "subject": VIEWER, "role": None},
            {"id": PARENT, "project_id": PID, "subject": "sam@acme.test", "role": None}]
    asked = approve(monkeypatch)
    calls = _closed_to_me(monkeypatch, {"my_role": "member"}, rows)
    await skill_projects.revoke_access(PID, "me")
    assert len(asked) == 1
    assert [(c["method"], c["path"]) for c in writes(calls)] == [
        ("DELETE", f"/projects/nodes/{PID}/grants/{GRANT}")]
    asked = approve(monkeypatch)
    calls = _closed_to_me(monkeypatch, {"my_role": "member"}, rows)
    out = await skill_projects.revoke_access(PID, "sam@acme.test")
    assert out.startswith("Refused:") and not asked and not writes(calls)
    # The owner never leaves a personal project, so no card asks.
    asked = approve(monkeypatch)
    calls = _closed_to_me(monkeypatch, {"my_role": None}, rows, personal=True)
    out = await skill_projects.revoke_access(PID, "me")
    assert out.startswith("Refused:") and not asked and not writes(calls)


async def test_a_leave_with_no_row_says_where_the_access_comes_from(monkeypatch) -> None:
    rows = [{"id": GRANT, "project_id": PID, "subject": "group:ops", "role": "member"}]
    asked = approve(monkeypatch)
    calls = _closed_to_me(monkeypatch, {"my_role": "member"}, rows)
    out = await skill_projects.revoke_access(PID, "me")
    assert "comes from a group" in out and not out.startswith("Refused:")
    assert not asked and not writes(calls)


async def test_project_access_offers_the_join(monkeypatch) -> None:
    _closed_to_me(monkeypatch, {"open_above": {"id": None, "name": None, "hidden": True},
                                "my_role": None}, [])
    assert "grant_access with subject me joins it" in await skill_projects.project_access(PID)
