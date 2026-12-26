"""WS-64 PJM-4: an assign that adds a member, in one transaction (R8).

Spec: ``project-docs/specs/one_projects_app.md`` §9g.3 rule 10 (D-OP-18). The
world is the one of ``test_project_members_r8.py``. ``_closed`` is its tree
with no ``org`` grant, so a person with no grant is not in the project.

**The mutations (R7).** ``A`` is ``authority.py``, ``T`` is ``tasks.py`` and
``B`` is ``bulk.py``.

* A1. ``A`` ``admit_assignees``: no ``may_add`` test.
  ``test_a_plain_member_adds_nobody``.
* A2. ``A`` ``assign_scope``: no ``open_projects`` test.
  ``test_an_open_project_keeps_the_rule_of_before``.
* A3. ``A`` ``admit_assignees``: the caller is not left out.
  ``test_a_reader_of_every_project_assigns_only_themselves``.
* A4. ``A`` ``admit_assignees``: no agent test. ``test_a_signed_agent_adds_nobody``.
* A5. ``T`` ``move_task_in``: no call. ``test_each_door_adds_and_assigns``.
* A6. ``B`` ``_apply_to_one``: the write in the first call.
  ``test_a_bulk_row_that_fails_adds_nobody``.
* A7. ``A`` ``PROJECT_PEOPLE_SQL``: no lead arm, or (A9) no group arm.
  ``test_a_member_assigns_a_member``.
* A8. ``assignees.py``: the order is ``name`` only.
  ``test_a_member_is_not_lost_behind_the_cap``.
* A10. ``tree.py`` ``delete_grant``: no ``got_tasks`` test, or no role test.
  ``test_undo_keeps_a_membership_in_use``.
* A11. ``assignees.py`` ``picker_scope``: a hidden project raises.
  ``test_members_come_first_and_the_rest_say_so``.
* A12. ``personal.py``: no ``members_added`` in the answer of organize.
  ``test_the_delegate_decision_names_who_joined``.
* A13. ``A`` ``admit_assignees``: no ``names_of``, or it sets a missing name (PJM-8).
  ``test_the_answer_holds_the_directory_name``.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

from tests.unit import test_project_members_r8 as m
from tests.unit import test_project_scope_r8 as sc

world = m.world
redis_fake = m.redis_fake
live_app = m.live_app
on = m.on
off = m.off
reader = sc.reader

#: Nobody grants these people anything in ``_closed``.
OUT, OUT2 = m.VIEWER, m.OWNER_P


def _closed(world) -> SimpleNamespace:
    t = m._tree(world)
    world.seeder.one("DELETE FROM pm_project_grants WHERE id = CAST(:g AS uuid)"
                     " RETURNING id", g=t.grants["org"])
    return t


def _held(world, task: str) -> set[str]:
    with world.admin.begin() as c:
        return {r.assignee for r in c.execute(m.text(
            "SELECT assignee FROM pm_task_assignees WHERE task_id = CAST(:t AS uuid)"),
            {"t": task})}


async def _put(world, who: str, task: str, *people: str):
    return await m._as(world, who, "PUT", f"/tasks/{task}/assignees",
                       {"assignees": list(people)})


@m._DB_GATE
class TestTheAssign:
    async def test_each_door_adds_and_assigns(self, on):
        t, src = _closed(on), _closed(on)
        # The write of the assignees.
        task = m._task(on, t, t.sub)
        r = await _put(on, m.PADMIN, task, OUT)
        assert r.status_code == 200, r.text
        [grant] = r.json()["members_added"]
        assert (grant["subject"], grant["project_id"]) == (OUT, t.sub)
        assert m._rows(on, t.sub)[OUT] == "member" and _held(on, task) == {OUT}
        assert (await m._as(on, OUT, "GET", f"/nodes/{t.sub}")).status_code == 200
        # A second task needs no second grant.
        r = await _put(on, m.PADMIN, m._task(on, t, t.sub), OUT)
        assert r.status_code == 200 and "members_added" not in r.json()
        # Undo: the assign, then the grant.
        assert (await _put(on, m.PADMIN, task)).status_code == 200
        r = await m._as(on, m.PADMIN, "DELETE", f"/nodes/{t.sub}/grants/{grant['grant_id']}")
        assert r.status_code == 200 and OUT not in m._rows(on, t.sub)
        # The create.
        r = await m._as(on, m.PADMIN, "POST", "/tasks", {
            "project_id": t.sub, "title": "new", "assignees": [OUT]})
        assert r.status_code == 201, r.text
        assert [g["subject"] for g in r.json()["members_added"]] == [OUT]
        # The bulk act.
        ids = [m._task(on, t, t.top), m._task(on, t, t.top)]
        r = await m._as(on, m.PADMIN, "POST", "/tasks/bulk",
                        {"task_ids": ids, "assignees_add": [OUT2]})
        assert r.json()["applied"] == 2, r.text
        assert [len(x.get("members_added", [])) for x in r.json()["results"]] == [1, 0]
        # The move with an assignee, into the new project.
        task = m._task(on, src, src.sub)
        r = await m._as(on, m.PADMIN, "POST", f"/tasks/{task}/move",
                        {"project_id": t.sub, "assignees": [OUT2]})
        assert r.status_code == 200, r.text
        assert OUT2 not in m._rows(on, src.sub) and _held(on, task) == {OUT2}

    async def test_the_answer_holds_the_directory_name(self, on):
        t = _closed(on)
        with on.admin.begin() as c:
            c.execute(m.text("DELETE FROM people WHERE lower(email) = ANY(:who)"),
                      {"who": [OUT, OUT2]})
            other = str(uuid.uuid4())
            c.execute(m.text("INSERT INTO organization (id, slug, display_name)"
                             " VALUES (CAST(:o AS uuid), :o, 'Other')"), {"o": other})
            # Another company names the same address. RLS keeps that name out.
            c.execute(m.text(
                "INSERT INTO people (organization_id, name, email) VALUES "
                "(CAST(:o AS uuid), 'Vera Rao', :e), (CAST(:x AS uuid), 'Not Mine', :f)"),
                {"o": on.org, "x": other, "e": OUT, "f": OUT2})
        r = await _put(on, m.PADMIN, m._task(on, t, t.sub), OUT, OUT2)
        assert r.status_code == 200, r.text
        got = {g["subject"]: g.get("name", "absent") for g in r.json()["members_added"]}
        assert got == {OUT: "Vera Rao", OUT2: "absent"}

    async def test_the_move_adds_to_the_new_project(self, on):
        t, src = _closed(on), _closed(on)
        task = m._task(on, src, src.sub)
        r = await m._as(on, m.PADMIN, "POST", f"/tasks/{task}/move",
                        {"project_id": t.sub, "assignees": [OUT]})
        assert r.status_code == 200, r.text
        assert [g["subject"] for g in r.json()["members_added"]] == [OUT]
        assert m._rows(on, t.sub)[OUT] == "member" and OUT not in m._rows(on, src.sub)

    async def test_a_plain_member_adds_nobody(self, on):
        t, src = _closed(on), _closed(on)
        task, other = m._task(on, t, t.sub), m._task(on, src, src.sub)
        for r in (
            await _put(on, m.MEMBER, task, OUT),
            await m._as(on, m.MEMBER, "POST", "/tasks", {
                "project_id": t.sub, "title": "pjm4 no", "assignees": [OUT]}),
            await m._as(on, m.MEMBER, "POST", f"/tasks/{other}/move",
                        {"project_id": t.sub, "assignees": [OUT]}),
        ):
            assert r.status_code == 403, r.text
            detail = r.json()["detail"]
            assert OUT in detail and m._a().ASSIGN_ADD_REFUSED in detail
            assert m.PADMIN in detail and "projects:" not in detail
        r = await m._as(on, m.MEMBER, "POST", "/tasks/bulk",
                        {"task_ids": [task], "assignees_add": [OUT], "patch": {"title": "x"}})
        [failed] = r.json()["failed"]
        assert m._a().ASSIGN_ADD_REFUSED in failed["reason"]
        assert OUT not in m._rows(on, t.sub) and not _held(on, task)
        with on.admin.begin() as c:
            assert not c.execute(m.text(
                "SELECT count(*) FROM pm_tasks WHERE title = 'pjm4 no'"
                " OR (id = CAST(:t AS uuid) AND title = 'x')"), {"t": task}).scalar()
            assert str(c.execute(m.text(
                "SELECT project_id FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
                {"t": other}).scalar()) == src.sub

    async def test_a_member_assigns_a_member(self, on):
        t = _closed(on)
        # By name above, by a group, by the lead, and on the project itself.
        for who in (m.PADMIN, m.GROUPIE, m.LEAD, m.SUBBER):
            r = await _put(on, m.MEMBER, m._task(on, t, t.sub), who)
            assert r.status_code == 200 and "members_added" not in r.json(), (who, r.text)
        # A member of the project below is not in the space.
        r = await _put(on, m.MEMBER, m._task(on, t, t.top), m.SUBBER)
        assert r.status_code == 403, r.text

    async def test_an_open_project_keeps_the_rule_of_before(self, on):
        t = m._tree(on)
        r = await _put(on, m.MEMBER, m._task(on, t, t.sub), OUT2)
        assert r.status_code == 200 and "members_added" not in r.json(), r.text
        assert OUT2 not in m._rows(on, t.sub)

    async def test_assign_to_me_always_works(self, on):
        t = _closed(on)
        task = m._task(on, t, t.sub)
        on.seeder.one("INSERT INTO pm_task_assignees (task_id, assignee, assigned_by,"
                      " organization_id) VALUES (CAST(:t AS uuid), :w, :w, CAST(:o AS uuid))"
                      " RETURNING assignee", t=task, w=OUT, o=on.org)
        # OUT sees the task as its assignee only. A person who is there stays.
        r = await _put(on, m.MEMBER, task, OUT, m.MEMBER)
        assert r.status_code == 200, r.text
        assert (await _put(on, OUT, task, m.MEMBER, OUT)).status_code == 200
        assert (await _put(on, OUT, task, m.MEMBER)).status_code == 200
        assert OUT not in m._rows(on, t.sub)

    async def test_a_reader_of_every_project_assigns_only_themselves(self, on, reader):
        t = _closed(on)
        task = m._task(on, t, t.sub)
        r = await _put(on, reader, task, reader)
        assert r.status_code == 200 and "members_added" not in r.json(), r.text
        assert _held(on, task) == {reader} and reader not in m._rows(on, t.sub)
        assert (await _put(on, reader, task, reader, OUT)).status_code == 403

    async def test_a_bulk_row_that_fails_adds_nobody(self, on):
        t = _closed(on)
        task = m._task(on, t, t.sub)
        r = await m._as(on, m.PADMIN, "POST", "/tasks/bulk", {
            "task_ids": [task], "assignees_add": [OUT], "patch": {"status": "No such lane"}})
        assert r.json()["failed"], r.text
        assert OUT not in m._rows(on, t.sub) and not _held(on, task)

    async def test_undo_keeps_a_membership_in_use(self, on):
        t = _closed(on)
        one, two = m._task(on, t, t.sub), m._task(on, t, t.sub)
        # A task from before the membership is no use of it.
        with on.admin.begin() as c:
            c.execute(m.text(
                "INSERT INTO pm_task_assignees (task_id, assignee, assigned_by, assigned_at)"
                " VALUES (CAST(:t AS uuid), :w, :w, now() - interval '1 day')"),
                {"t": m._task(on, t, t.sub), "w": OUT})
        [grant] = (await _put(on, m.PADMIN, one, OUT)).json()["members_added"]
        path = f"/nodes/{t.sub}/grants/{grant['grant_id']}?only_if_unused=true"

        async def undo(want: int) -> None:
            r = await m._as(on, m.PADMIN, "DELETE", path)
            assert r.status_code == want, r.text
            assert (OUT in m._rows(on, t.sub)) is (want != 200)
        # They hold a second task by now, so the undo of the first keeps them.
        await _put(on, m.PADMIN, two, OUT)
        await _put(on, m.PADMIN, one)
        await undo(409)
        # A task of a project below counts too, because the grant opens it.
        below = m._task(on, t, m._sub(on, "Below", t.sub))
        await _put(on, m.PADMIN, below, OUT)
        await _put(on, m.PADMIN, two)
        await undo(409)
        await _put(on, m.PADMIN, below)
        # They became a project admin since.
        await _put(on, m.PADMIN, two)
        for role, want in (("admin", 409), ("member", 200)):
            r = await m._as(on, m.PADMIN, "POST", f"/nodes/{t.sub}/grants",
                            {"subject": OUT, "role": role})
            assert r.status_code == 201, r.text
            await undo(want)

    async def test_the_delegate_decision_names_who_joined(self, on):
        t, src = _closed(on), _closed(on)
        task = m._task(on, src, src.sub)
        await _put(on, m.PADMIN, task, m.PADMIN)
        r = await m._as(on, m.PADMIN, "POST", f"/my/tasks/{task}/organize", {
            "kind": "delegate", "project_id": t.sub, "next_action": "do it",
            "assignee": {"name": "Out", "email": OUT}})
        assert r.status_code == 200, r.text
        assert [a["subject"] for a in r.json()["members_added"]] == [OUT]

    async def test_a_signed_agent_adds_nobody(self, on):
        t, a = _closed(on), m._a()
        user = SimpleNamespace(email=m.PADMIN, organization_id=on.org, agent=object(),
                               permissions=frozenset())

        async def work(db):
            return await a.admit_assignees(db, user, t.sub, [OUT])
        assert await m._bound(on, work) == []
        assert OUT not in m._rows(on, t.sub)

    async def test_flag_off_an_assign_adds_nobody(self, off):
        t = _closed(off)
        r = await _put(off, m.MEMBER, m._task(off, t, t.sub), OUT)
        assert r.status_code == 200 and "members_added" not in r.json(), r.text
        assert OUT not in m._rows(off, t.sub)


@m._DB_GATE
class TestThePicker:
    async def test_members_come_first_and_the_rest_say_so(self, on):
        t = _closed(on)

        async def pick(who: str, project: str) -> dict:
            r = await m._as(on, who, "GET", f"/assignees?project_id={project}")
            assert r.status_code == 200, r.text
            return r.json()
        got = await pick(m.MEMBER, t.sub)
        assert got["may_add"] is False
        flags = [p["member"] for p in got["people"]]
        assert flags == sorted(flags, reverse=True)
        assert (await pick(m.PADMIN, t.sub))["may_add"] is True
        got = await pick(m.MEMBER, m._tree(on).sub)
        assert got["may_add"] is None and {p["member"] for p in got["people"]} <= {None}
        # Undo and the chat card read the same answer.
        path = f"/nodes/{t.sub}/audience?people={OUT},{m.SUBBER},{m.PADMIN}"
        for who, may in ((m.MEMBER, False), (m.PADMIN, True)):
            view = (await m._as(on, who, "GET", path)).json()
            assert (view["joins"], view["may_add"]) == ([OUT], may)
            assert view["refused"] == ("" if may else m._a().ASSIGN_ADD_REFUSED)
        # A project that they do not see says nothing, and still lists people.
        got = await pick(OUT, t.sub)
        assert got["may_add"] is None and got["people"]
        assert {p["member"] for p in got["people"]} == {None}

    async def test_a_member_is_not_lost_behind_the_cap(self, on):
        t = _closed(on)
        with on.admin.begin() as c:
            for i in range(10):
                c.execute(m.text(
                    "INSERT INTO people (name, email, status, organization_id)"
                    " VALUES (:n, :e, 'active', CAST(:o AS uuid)) ON CONFLICT DO NOTHING"),
                    {"n": f"Aaa {i}", "e": f"aaa{i}@mcpwrites.test", "o": on.org})
            c.execute(m.text("DELETE FROM people WHERE lower(email) = :e"), {"e": m.SUBBER})
            c.execute(m.text(
                "INSERT INTO people (name, email, status, organization_id)"
                " VALUES ('Zzz', :e, 'active', CAST(:o AS uuid))"),
                {"e": m.SUBBER.upper(), "o": on.org})
        r = await m._as(on, m.MEMBER, "GET", f"/assignees?project_id={t.sub}")
        got = {p["assignee"].lower(): p["member"] for p in r.json()["people"]}
        assert got.get(m.SUBBER) is True, got
        assert False in got.values()

    async def test_flag_off_the_answers_are_the_ones_of_before(self, off):
        t = _closed(off)
        r = await m._as(off, m.MEMBER, "GET", f"/assignees?project_id={t.sub}")
        assert r.json()["may_add"] is None
        # Flag off the project is not read, so a person who sees only the task
        # still gets the list.
        r = await m._as(off, OUT, "GET", f"/assignees?project_id={t.sub}")
        assert r.status_code == 200 and r.json()["people"]
        view = (await m._as(off, m.MEMBER, "GET", f"/nodes/{t.sub}/audience?people={OUT}")).json()
        assert "joins" not in view and "may_add" not in view
