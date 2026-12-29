"""WS-64 PJM-7: a removed person gets no new project role (R8).

Spec: ``project-docs/specs/one_projects_app.md`` §9g.3 rule 13 (D-OP-18). The
world is the one of ``test_project_members_r8.py``, and each test drives the
real door.

**The mutations (R7).** ``A`` is ``authority.py``, ``T`` is ``tree.py``.

* R1. ``T`` ``create_grant``, or R2. ``A`` ``admit_assignees``, or R3. ``A``
  ``assert_may_change_lead``, or R4. ``T`` ``create_node_in``: no
  ``refuse_removed``. ``test_each_door_refuses_a_removed_person``, one row each.
* R5. ``A`` ``removed_among``: no ``FOR SHARE``.
  ``test_a_new_role_waits_for_a_removal``.
* R6. ``T`` ``create_grant`` or ``create_node_in``: the account after the project
  lock. The same test: the project is then no longer free.
* R7. ``A`` ``ACCOUNTS_SQL``: no organization line.
  ``test_only_the_account_of_this_organization_counts``.
* R8. ``assignees.py``: no line for the removed people.
  ``test_the_picker_leaves_a_removed_person_out``.
* R12. ``A`` ``removed_among``: no ``vanished``.
  ``test_a_new_role_waits_for_a_purge``.
* R13. ``A`` ``ACCOUNTS_SQL``: ``email`` and not ``lower(email)`` in the ``WHERE``.
  ``test_an_account_with_capitals_counts``.
* R14. ``A`` ``removed_people``: ``status <> 'active'``.
  ``test_the_picker_leaves_a_removed_person_out``.
* R15. ``bulk.py``: no first check.
  ``test_a_bulk_assign_refuses_before_it_edits``.
* R16. ``A`` ``removed_among``: any address with no account turns it off.
  ``test_a_removed_person_beside_a_new_address``.
* R17. ``import_writer.py`` ``_importer_runs_space``: no check.
  ``test_the_importer_who_was_removed_runs_no_space``.
* R9. ``candidates.py``: no removed people in ``exclude``, or R10. ``T``
  ``read_project_audience``: no read of the removed people.
  ``test_suggested_and_the_chat_card_know_a_removed_person``.
* R11. ``T`` ``create_node_in``: no lock on the creator.
  ``test_a_create_waits_for_the_removal_of_its_creator``.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit import test_project_assign_adds_r8 as a
from tests.unit import test_project_members_r8 as m

world = m.world
redis_fake = m.redis_fake
live_app = m.live_app
on = m.on
off = m.off
pytestmark = m._DB_GATE

GONE = a.OUT


def _status(world, status: str) -> None:
    with world.admin.begin() as c:
        c.execute(text("UPDATE app_user SET status = :s WHERE lower(email) = :e"),
                  {"s": status, "e": GONE})


@pytest.fixture
def removed(world):
    _status(world, "removed")
    yield
    _status(world, "active")


@pytest.fixture
def back(world):
    yield
    _status(world, "active")


async def _door(world, door: str, t, by: str = m.PADMIN, who: str = GONE) -> object:
    """One new role for *who*."""
    if door == "share":
        return await m._as(world, by, "POST", f"/nodes/{t.sub}/grants",
                           {"subject": who.title()})
    if door == "assign":
        return await a._put(world, by, m._task(world, t, t.sub), who)
    if door == "bulk":
        return await m._as(world, by, "POST", "/tasks/bulk", {
            "task_ids": [m._task(world, t, t.sub)], "assignees_add": [who]})
    if door == "lead":
        return await m._as(world, by, "PATCH", f"/nodes/{t.sub}", {"lead": who})
    return await m._as(world, by, "POST", "/nodes", {
        "name": f"n {uuid.uuid4().hex[:6]}", "parent_project_id": t.sub, "lead": who})


def _no_role(world, t, who: str = GONE) -> None:
    with world.admin.begin() as c:
        assert not c.execute(text(
            "SELECT 1 FROM pm_project_grants WHERE lower(subject) = :e UNION ALL "
            "SELECT 1 FROM pm_projects WHERE lower(lead) = :e AND"
            " (id = CAST(:s AS uuid) OR parent_project_id = CAST(:s AS uuid))"),
            {"e": who, "s": t.sub}).fetchall()


def _account(world, status: str) -> str:
    """A new account, stored with capitals."""
    who = f"P7-{uuid.uuid4().hex[:8]}@Pjm7.Test"
    with world.admin.begin() as c:
        c.execute(text("INSERT INTO app_user (email, display_name, organization_id, status)"
                       " VALUES (:e, :e, CAST(:o AS uuid), :s)"),
                  {"e": who, "o": world.org, "s": status})
    return who


DOORS = ["share", "assign", "lead", "create"]


@pytest.fixture
def clean(world):
    with world.admin.begin() as c:
        c.execute(text("DELETE FROM pm_project_grants WHERE lower(subject) = :e"), {"e": GONE})


@pytest.mark.parametrize("door", DOORS)
async def test_each_door_refuses_a_removed_person(on, clean, removed, door) -> None:
    t = a._closed(on)
    r = await _door(on, door, t)
    assert r.status_code == 422 and "Removed from the organization" in r.text, r.text
    _no_role(on, t)
    # The same door works again after a new invitation.
    _status(on, "active")
    r = await _door(on, door, t)
    assert r.status_code in (200, 201), r.text


async def test_flag_off_share_refuses_too(off, clean, removed) -> None:
    # Flag off, the role of a project admin gives no right, so an org admin asks.
    t = m._tree(off)
    assert (await _door(off, "share", t, m.ORGADMIN)).status_code == 422
    # The assign gives no role with the flag off, so it stays as it was.
    assert (await _door(off, "assign", t, m.ORGADMIN)).status_code == 200
    _no_role(off, t)


async def test_an_address_with_no_account_keeps_its_rule(on) -> None:
    t = a._closed(on)
    who = f"new-{uuid.uuid4().hex[:6]}@pjm7.test"
    r = await m._as(on, m.PADMIN, "POST", f"/nodes/{t.sub}/grants", {"subject": who})
    assert r.status_code in (200, 201), r.text


@pytest.mark.parametrize("door", DOORS)
async def test_a_new_role_waits_for_a_removal(on, clean, back, door) -> None:
    """The removal is not committed yet. The new role waits for the account, and
    the project is still free, so the two cannot deadlock."""
    t = a._closed(on)
    with on.admin.connect() as held:
        held.execute(text("UPDATE app_user SET status = 'removed' WHERE lower(email) = :e"),
                     {"e": GONE})
        act = asyncio.create_task(_door(on, door, t))
        await asyncio.sleep(1.5)
        assert not act.done(), "the new role did not wait for the removal"
        if door != "assign":
            held.execute(text("SELECT id FROM pm_projects WHERE id = CAST(:p AS uuid)"
                              " FOR NO KEY UPDATE NOWAIT"), {"p": t.sub})
        held.commit()
        r = await asyncio.wait_for(act, 20)
    assert r.status_code == 422, r.text
    _no_role(on, t)


async def test_only_the_account_of_this_organization_counts(on, removed) -> None:
    # As the superuser, because RLS hides the fault from the app role.
    sql = text(m._a().ACCOUNTS_SQL)
    with on.admin.begin() as c:
        assert [r.status for r in c.execute(sql, {"org": on.org, "who": [GONE]})] == ["removed"]
        assert not c.execute(sql, {"org": str(uuid.uuid4()), "who": [GONE]}).fetchall()


async def test_the_picker_leaves_a_removed_person_out(on, clean, removed) -> None:
    t = a._closed(on)

    async def listed() -> bool:
        r = await m._as(on, m.PADMIN, "GET",
                        f"/assignees?project_id={t.sub}&q={GONE.split('@')[0]}")
        return GONE in {p["assignee"].lower() for p in r.json()["people"]}
    with on.admin.begin() as c:
        c.execute(text("INSERT INTO people (name, email, status, organization_id)"
                       " VALUES ('Gone', :e, 'active', CAST(:o AS uuid)) ON CONFLICT DO NOTHING"),
                  {"e": GONE, "o": on.org})
    assert not await listed()
    _status(on, "suspended")
    assert await listed()
    _status(on, "active")
    assert await listed()


async def test_suggested_and_the_chat_card_know_a_removed_person(on, clean, removed) -> None:
    from gateway.routes.projects import candidates as c_mod

    t = a._closed(on)
    task = m._task(on, t, t.sub)
    seen: list[set[str]] = []

    async def spy(*_a, exclude, **_k):
        seen.append(set(exclude))
        return {"hr_visible": True, "candidates": []}
    real, c_mod.candidates_body = c_mod.candidates_body, spy
    try:
        assert (await m._as(on, m.PADMIN, "GET", f"/tasks/{task}/candidates")).status_code == 200
        _status(on, "active")
        assert (await m._as(on, m.PADMIN, "GET", f"/tasks/{task}/candidates")).status_code == 200
    finally:
        c_mod.candidates_body = real
    assert GONE in seen[0] and GONE not in seen[1]

    card = f"/nodes/{t.sub}/audience?people={GONE}"
    ok = (await m._as(on, m.PADMIN, "GET", card)).json()
    assert ok["joins"] == [GONE] and ok["may_add"] is True and ok["refused"] == ""
    _status(on, "removed")
    no = (await m._as(on, m.PADMIN, "GET", card)).json()
    assert no["may_add"] is False and "Removed from the organization" in no["refused"]


async def test_a_create_waits_for_the_removal_of_its_creator(on) -> None:
    t = a._closed(on)
    name = f"n {uuid.uuid4().hex[:6]}"
    with on.admin.connect() as held:
        held.execute(text("UPDATE app_user SET status = 'removed' WHERE lower(email) = :e"),
                     {"e": m.PADMIN.lower()})
        act = asyncio.create_task(m._as(on, m.PADMIN, "POST", "/nodes", {
            "name": name, "parent_project_id": t.sub}))
        await asyncio.sleep(1.5)
        assert not act.done(), "the create did not wait"
        held.commit()
        r = await asyncio.wait_for(act, 20)
    with on.admin.begin() as c:
        c.execute(text("UPDATE app_user SET status = 'active' WHERE lower(email) = :e"),
                  {"e": m.PADMIN.lower()})
        assert not c.execute(text("SELECT 1 FROM pm_projects WHERE name = :n"),
                             {"n": name}).fetchall()
    assert r.status_code in (401, 403, 422), r.text


@pytest.mark.parametrize("door", DOORS)
async def test_a_new_role_waits_for_a_purge(on, door) -> None:
    """A purge deletes the account. The door that waited must not read that as
    an address with no account."""
    t, who = a._closed(on), _account(on, "active")
    low = who.lower()
    with on.admin.connect() as held:
        assert held.execute(text("DELETE FROM app_user WHERE email = :e"), {"e": who}).rowcount == 1
        act = asyncio.create_task(_door(on, door, t, who=low))
        await asyncio.sleep(1.5)
        assert not act.done(), "the new role did not wait for the purge"
        held.commit()
        r = await asyncio.wait_for(act, 20)
    assert r.status_code == 422, r.text
    _no_role(on, t, low)


async def test_an_account_with_capitals_counts(on) -> None:
    t, who = a._closed(on), _account(on, "removed").lower()
    for door in DOORS:
        assert (await _door(on, door, t, who=who)).status_code == 422, door
    _no_role(on, t, who)


async def test_a_bulk_assign_refuses_before_it_edits(on, clean, removed) -> None:
    t = a._closed(on)
    ids = [m._task(on, t, t.sub), m._task(on, t, t.sub)]
    r = await m._as(on, m.PADMIN, "POST", "/tasks/bulk", {
        "task_ids": ids, "assignees_add": [GONE], "patch": {"importance": 3}})
    assert r.status_code == 200, r.text
    assert r.json()["applied"] == 0 and len(r.json()["failed"]) == 2, r.text
    assert "Removed from the organization" in r.text
    _no_role(on, t)


async def test_a_removed_person_beside_a_new_address(on, clean, removed) -> None:
    async def go(db) -> list[str]:
        return await m._a().removed_among(db, on.org, ["aa@pjm7.test", GONE, "zz@pjm7.test"])
    assert await m._bound(on, go) == [GONE]


async def test_the_importer_who_was_removed_runs_no_space(on, clean, removed, monkeypatch) -> None:
    from gateway.routes.projects import import_writer as iw

    t = a._closed(on)

    async def go(db) -> None:
        await iw._importer_runs_space(db, str(on.org), t.sub, GONE)
    with pytest.raises(iw.ImportRefused, match="Removed from the organization"):
        await m._bound(on, go)
    _no_role(on, t)
    m._flag(monkeypatch, "")
    await m._bound(on, go)
    _no_role(on, t)
    m._flag(monkeypatch, str(on.org))
    _status(on, "active")
    await m._bound(on, go)
    assert m._rows(on, t.sub)[GONE] == "admin"
