"""WS-64 PJM-2: the one read of the Members dialog (D-OP-18 rule 7).

Spec: ``project-docs/specs/one_projects_app.md`` §9f.3. The world is the one of
``test_project_members_r8.py``: the real gateway app, a role that does not
bypass RLS, and a space ``top`` with a project ``sub`` below it.

Run it as that file says.

**The mutations (R7).** ``P`` is ``routes/projects/members.py``.

* P1. ``P`` ``source``: always the name. ``test_a_hidden_space_is_never_named``.
* P2. ``P`` ``merge_members``: the nearest row only.
  ``test_an_admin_of_the_space_reads_as_an_admin``.
* P3. ``P`` ``list_members``: no ``in_personal_tree`` test.
  ``test_a_personal_project_lists_nobody``.
* P4. ``P`` ``list_members``: no ``members_on`` test. ``test_flag_off_says_only_that``.
* P5. ``P`` ``_MEMBERS_SQL``: no ``owned_by`` line.
  ``test_a_stray_grant_on_a_personal_tree_makes_no_member``.
* P6. ``P`` ``what_goes``: no read of the other grants.
  ``test_the_read_says_what_the_reader_loses``.
* P7. ``authority.py`` ``PROJECT_ADMINS_SQL``: no ``owned_by`` line on a person.
  ``test_a_stray_grant_on_a_personal_tree_makes_no_member``.
* P8. ``P`` ``stays_admin``: always ``None``. ``test_the_read_says_who_stays_an_admin``.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

from tests.unit import test_project_members_r8 as m

world = m.world
redis_fake = m.redis_fake
live_app = m.live_app
on = m.on
off = m.off


def test_a_subject_shows_once_and_an_admin_above_still_shows() -> None:
    from gateway.routes.projects.members import merge_members

    def g(subject: str, role: str | None, depth: int) -> SimpleNamespace:
        return SimpleNamespace(subject=subject, role=role, depth=depth)

    rows = [g("a@x.io", "admin", 0), g("b@x.io", None, 0), g("org", None, 0),
            g("a@x.io", "admin", 1), g("B@x.io", "admin", 1), g("c@x.io", None, 1),
            g("c@x.io", None, 2)]
    assert [(r.subject, r.depth) for r in merge_members(rows)] == [
        ("a@x.io", 0), ("b@x.io", 0), ("B@x.io", 1), ("c@x.io", 1)]


@m._DB_GATE
class TestTheRead:
    async def _read(self, world, who: str, project: str) -> dict:
        r = await m._as(world, who, "GET", f"/nodes/{project}/members")
        assert r.status_code == 200, r.text
        return r.json()

    async def test_the_members_of_a_space(self, on):
        t = m._tree(on)
        read = await self._read(on, m.PADMIN, t.top)
        rows = {r["subject"]: r for r in read["rows"]}
        # `Seeder.project` gives its own member a grant on each project.
        assert set(rows) == {m.PADMIN, m.MEMBER, "group:crew", m.LEAD, m.w.MEMBER}
        assert rows[m.PADMIN]["role"] == "admin" and rows[m.PADMIN]["you"] is True
        assert rows[m.PADMIN]["grant_id"] == t.grants[m.PADMIN]
        assert rows[m.MEMBER]["role"] == "member" and rows[m.MEMBER]["source"] is None
        crew = rows["group:crew"]
        assert (crew["kind"], crew["name"], crew["people"]) == ("group", "Crew", 1)
        lead = rows[m.LEAD]
        assert lead["lead"] and lead["role"] == "admin" and lead["grant_id"] is None
        assert read["open_here"] == t.grants["org"] and read["open_above"] is None
        assert read["may_write"] is True and read["refusal"] == ""
        assert read["company"] == "pjm1" and read["personal"] is False

    async def test_a_member_reads_the_names_to_ask(self, on):
        t = m._tree(on)
        for who in (m.VIEWER, m.MEMBER):
            read = await self._read(on, who, t.top)
            assert read["may_write"] is False
            assert read["refusal"] == m._a().GRANT_WRITE_REFUSED_MEMBERS
            assert [a["address"] for a in read["admins"]] == sorted([m.LEAD, m.PADMIN])

    async def test_an_access_from_above_names_its_project(self, on):
        t = m._tree(on)
        read = await self._read(on, m.PADMIN, t.sub)
        rows = {r["subject"]: r for r in read["rows"]}
        assert rows[m.SUBBER]["source"] is None and rows[m.SUBBER]["grant_id"]
        above = rows[m.MEMBER]
        assert above["grant_id"] is None, "a row above does not change here"
        assert above["source"]["id"] == t.top and above["source"]["name"].startswith("Top ")
        assert read["open_here"] is None and read["open_above"]["id"] == t.top

    async def test_a_hidden_space_is_never_named(self, on):
        t = m._tree(on)
        on.seeder.one("DELETE FROM pm_project_grants WHERE id = CAST(:g AS uuid)"
                      " RETURNING id", g=t.grants["org"])
        r = await m._as(on, m.SUBBER, "GET", f"/nodes/{t.sub}/members")
        read = r.json()
        rows = {x["subject"]: x for x in read["rows"]}
        assert rows[m.PADMIN]["source"] == {"id": None, "name": None, "hidden": True}
        assert t.top not in r.text and "Top " not in r.text
        r = await m._as(on, m.SUBBER, "GET", f"/nodes/{t.top}/members")
        assert r.status_code == 404, r.text

    async def test_an_admin_of_the_space_reads_as_an_admin(self, on):
        t = m._tree(on)
        m._grant(on, t.sub, m.PADMIN, "member")
        read = await self._read(on, m.PADMIN, t.sub)
        got = [(r["role"], r["source"] is None) for r in read["rows"]
               if r["subject"] == m.PADMIN]
        assert got == [("member", True), ("admin", False)]

    async def test_a_personal_project_lists_nobody(self, on):
        root = on.seeder.project("Mine")
        on.seeder.one("UPDATE pm_projects SET personal_owner = :o, created_by = :o"
                      " WHERE id = CAST(:p AS uuid) RETURNING id", o=m.OWNER_P, p=root)
        m._grant(on, root, m.OWNER_P)
        read = await self._read(on, m.OWNER_P, root)
        assert read["personal"] is True and read["rows"] == [] and not read["may_write"]

    async def test_a_stray_grant_on_a_personal_tree_makes_no_member(self, on):
        """A team project under a personal root (migration 297), and stray grants
        on that root. They open nothing, so the read must not show them."""
        t = m._tree(on)
        root = on.seeder.project("Mine")
        on.seeder.one("UPDATE pm_projects SET personal_owner = :o, lead = NULL"
                      " WHERE id = CAST(:p AS uuid) RETURNING id", o=m.VIEWER, p=root)
        for subject, role in (("org", None), (m.MEMBER, "admin"), ("group:crew", "admin")):
            m._grant(on, root, subject, role)
        on.seeder.one("UPDATE pm_projects SET parent_project_id = CAST(:r AS uuid)"
                      " WHERE id = CAST(:p AS uuid) RETURNING id", r=root, p=t.top)
        read = await self._read_node(on, t.top)
        assert read["open_above"] is None
        assert not [r for r in read["rows"] if r["source"]]
        assert [a["address"] for a in read["admins"]] == sorted([m.LEAD, m.PADMIN])
        assert await m._bound(on, lambda db: m._a().project_admins(db, on.org, t.top)) == (
            sorted([m.LEAD, m.PADMIN]))

    async def _read_node(self, world, project: str) -> dict:
        """The rows as the SQL gives them, for a tree that the route may hide."""
        from gateway.routes.projects import members as mod
        from sqlalchemy import text

        walk = {"pid": project, "org": world.org, "max_depth": 64}

        async def go(db):
            grants = (await db.execute(text(mod._MEMBERS_SQL), {**walk, "me": ""})).fetchall()
            admins = await m._a().project_admins(db, world.org, project)
            return {
                "rows": [{"source": g.depth} for g in grants if g.subject != "org"],
                "open_above": next((g for g in grants if g.subject == "org" and g.depth), None),
                "admins": [{"address": a} for a in admins],
            }

        return await m._bound(world, go)

    async def test_a_lead_of_the_space_reads_as_an_admin(self, on):
        t = m._tree(on)
        m._grant(on, t.sub, m.LEAD)
        read = await self._read(on, m.PADMIN, t.sub)
        got = [(r["role"], r["lead"], r["source"] and r["source"]["id"])
               for r in read["rows"] if r["subject"] == m.LEAD]
        assert got == [("member", False, None), ("admin", True, t.top)]

    async def test_a_lead_above_with_a_plain_grant_shows_once(self, on):
        t = m._tree(on)
        m._grant(on, t.top, m.LEAD)
        for project, source in ((t.top, None), (t.sub, t.top)):
            read = await self._read(on, m.PADMIN, project)
            got = [(r["role"], r["lead"], r["source"] and r["source"]["id"])
                   for r in read["rows"] if r["subject"] == m.LEAD]
            assert got == [("admin", True, source)]

    async def test_the_read_says_who_stays_an_admin(self, on):
        """A lower role on the sub-project takes nothing from these people."""
        t = m._tree(on)
        on.seeder.one("UPDATE pm_project_grants SET role = 'admin' WHERE id = CAST(:g AS uuid)"
                      " RETURNING id", g=t.grants["crew"])
        # PADMIN is an admin of the space, LEAD leads it, GROUPIE is in the crew.
        for who in (m.PADMIN, m.LEAD, m.GROUPIE, m.VIEWER):
            m._grant(on, t.sub, who, role="admin")
        read = await self._read(on, m.PADMIN, t.sub)
        got = {r["subject"]: r["stays_admin"] for r in read["rows"] if r["grant_id"]}
        assert {who: got[who] for who in (m.PADMIN, m.LEAD, m.GROUPIE, m.VIEWER)} == {
            m.PADMIN: "above", m.LEAD: "above", m.GROUPIE: "group", m.VIEWER: None}
        rows = {r["subject"]: r for r in (await self._read(on, m.PADMIN, t.top))["rows"]}
        assert rows[m.LEAD]["stays_admin"] == "lead"
        assert rows[m.PADMIN]["stays_admin"] is None

    async def test_the_read_says_what_the_reader_loses(self, on):
        """The dialog asks before a write that takes the reader's own access."""
        t = m._tree(on)
        # The lead has no grant of their own, so only the company lets them in.
        assert (await self._read(on, m.LEAD, t.top))["open_last_sight"] is True
        read = await self._read(on, m.PADMIN, t.top)
        assert read["open_last_sight"] is False
        rows = {r["subject"]: r for r in read["rows"]}
        assert (rows[m.PADMIN]["last_sight"], rows[m.PADMIN]["last_admin"]) == (False, True)
        assert not rows[m.MEMBER]["last_sight"] and not rows[m.MEMBER]["last_admin"]
        on.seeder.one("DELETE FROM pm_project_grants WHERE id = CAST(:g AS uuid)"
                      " RETURNING id", g=t.grants["org"])
        rows = {r["subject"]: r for r in (await self._read(on, m.GROUPIE, t.top))["rows"]}
        assert rows["group:crew"]["last_sight"] is True
        assert rows[m.PADMIN]["last_sight"] is False

    async def test_the_tree_says_that_members_are_on(self, on):
        assert (await m._as(on, m.MEMBER, "GET", "/tree")).json()["members_on"] is True


@m._DB_GATE
async def test_flag_off_says_only_that(off):
    t = m._tree(off)
    r = await m._as(off, m.MEMBER, "GET", f"/nodes/{t.top}/members")
    assert r.json() == {"members_on": False}
    assert "members_on" not in (await m._as(off, m.MEMBER, "GET", "/tree")).json()
