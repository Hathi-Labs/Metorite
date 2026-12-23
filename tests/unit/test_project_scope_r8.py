"""WS-64 PJM-3: my projects, Browse, Join, Leave and the admin switch (R8).

Spec: ``project-docs/specs/one_projects_app.md`` §9g.3 rule 9 (D-OP-18). The
world is the one of ``test_project_members_r8.py``: the real gateway app and a
role that does not bypass RLS. A space ``top`` is open to everyone, and it
holds a project ``sub``.

**The mutations (R7).** ``A`` is ``authority.py`` and ``S`` is ``scope.py``.

* S1. ``A`` ``assert_may_add_grant``: no ``open_projects`` test.
  ``test_a_closed_project_has_no_join``.
* S2. ``A`` ``assert_may_add_grant``: each role passes.
  ``test_a_join_never_makes_an_admin``.
* S3. ``A`` ``_own_email_grant``: no compare with the caller.
  ``test_a_join_and_a_leave_are_for_oneself_only``.
* S4. ``A`` ``_own_email_grant``: no ``members_on`` test.
  ``test_flag_off_has_no_join_no_leave_and_no_switch``.
* S5. ``A`` ``_own_email_grant``: no agent test. ``test_a_signed_agent_does_neither``.
* S6. ``A`` ``OPEN_PROJECTS_SQL``: no ``subject = 'org'`` line.
  ``test_the_tree_says_which_projects_are_mine``.
* S7. ``S`` ``put_my_scope``: no ``may_see_all`` test.
  ``test_the_switch_is_for_a_person_who_sees_each_project``.
* S8. ``A`` ``OPEN_PROJECTS_SQL``: the walk enters a personal tree.
  ``test_no_walk_enters_a_personal_tree``.
* S9. ``A`` ``OPEN_PROJECTS_SQL``: no ``sealed_at`` lines.
  ``test_no_walk_enters_a_sealed_tree``.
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

READER = "reader@mcpwrites.test"


def _flat(nodes: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for n in nodes:
        out[n["id"]] = n
        out.update(_flat(n["children"]))
    return out


async def _tree_of(world, who: str) -> dict:
    r = await m._as(world, who, "GET", "/tree")
    assert r.status_code == 200, r.text
    return r.json()


async def _join(world, who: str, project: str, **body):
    return await m._as(world, who, "POST", f"/nodes/{project}/grants",
                       {"subject": who, **body})


@pytest.fixture
def reader(live_app):
    """A person with ``data:org:read``, made once."""
    if not live_app.seeder.one(
        "SELECT (SELECT 1 FROM app_user WHERE email = :e) AS found", e=READER,
    ):
        live_app.seeder.member(READER, ["feature:projects", "data:org:read"])
    return READER


@m._DB_GATE
class TestMyProjects:
    async def test_the_tree_says_which_projects_are_mine(self, on):
        t = m._tree(on)
        want = {m.VIEWER: (None, None), m.MEMBER: ("member", "member"),
                m.GROUPIE: ("member", "member"), m.PADMIN: ("admin", "admin"),
                m.LEAD: ("admin", "admin"), m.SUBBER: (None, "member")}
        for who, (top, sub) in want.items():
            nodes = _flat((await _tree_of(on, who))["rows"])
            assert (nodes[t.top]["my_role"], nodes[t.sub]["my_role"]) == (top, sub), who
            assert nodes[t.top]["open_to_all"] and nodes[t.sub]["open_to_all"], who
        on.seeder.one("DELETE FROM pm_project_grants WHERE id = CAST(:g AS uuid)"
                      " RETURNING id", g=t.grants["org"])
        nodes = _flat((await _tree_of(on, m.MEMBER))["rows"])
        assert nodes[t.top]["open_to_all"] is False

    async def test_join_and_leave(self, on):
        t = m._tree(on)
        r = await _join(on, m.VIEWER, t.sub)
        assert r.status_code == 201, r.text
        assert m._rows(on, t.sub)[m.VIEWER] in (None, "member")
        nodes = _flat((await _tree_of(on, m.VIEWER))["rows"])
        assert nodes[t.sub]["my_role"] == "member" and nodes[t.top]["my_role"] is None
        gone = await m._as(on, m.VIEWER, "DELETE", f"/nodes/{t.sub}/grants/{r.json()['id']}")
        assert gone.status_code == 200, gone.text
        nodes = _flat((await _tree_of(on, m.VIEWER))["rows"])
        assert nodes[t.sub]["my_role"] is None

    async def test_a_closed_project_has_no_join(self, on):
        t = m._tree(on)
        on.seeder.one("DELETE FROM pm_project_grants WHERE id = CAST(:g AS uuid)"
                      " RETURNING id", g=t.grants["org"])
        # SUBBER reads `sub` by name and leaves the space out of sight.
        assert (await _join(on, m.VIEWER, t.sub)).status_code == 404
        other = m._sub(on, "Below", t.sub)
        assert (await _join(on, m.SUBBER, other)).status_code == 403

    async def test_a_join_never_makes_an_admin(self, on):
        t = m._tree(on)
        assert (await _join(on, m.VIEWER, t.top, role="admin")).status_code == 403
        assert (await _join(on, m.VIEWER, t.top, role="member")).status_code == 201
        # A join with no role keeps the role that a person has.
        assert (await _join(on, m.PADMIN, t.top)).status_code == 201
        assert m._rows(on, t.top)[m.PADMIN] == "admin"

    async def test_a_join_and_a_leave_are_for_oneself_only(self, on):
        t = m._tree(on)
        for subject in (m.LEAD, "group:crew", "org"):
            r = await m._as(on, m.VIEWER, "POST", f"/nodes/{t.sub}/grants",
                            {"subject": subject})
            assert r.status_code == 403, subject
        for key in (m.MEMBER, "crew", "org"):
            r = await m._as(on, m.VIEWER, "DELETE", f"/nodes/{t.top}/grants/{t.grants[key]}")
            assert r.status_code == 403, key

    async def test_the_last_project_admin_cannot_leave(self, on):
        top = on.seeder.project("Solo")
        grant = m._grant(on, top, m.PADMIN, "admin")
        r = await m._as(on, m.PADMIN, "DELETE", f"/nodes/{top}/grants/{grant}")
        assert r.status_code == 409 and r.json()["detail"] == m._a().LAST_ADMIN_REFUSED

    async def test_a_signed_agent_does_neither(self, on):
        t = m._tree(on)
        a = m._a()

        def person(agent):
            return SimpleNamespace(email=m.VIEWER, organization_id=on.org, agent=agent,
                                   has_permission=lambda _p: False)

        node = SimpleNamespace(id=t.top, personal_owner=None, parent_project_id=None)

        async def tries(db, agent):
            out = []
            for call in (a.assert_may_add_grant(db, person(agent), node, m.VIEWER, None),
                         a.assert_may_revoke_grant(db, person(agent), node, m.VIEWER)):
                try:
                    await call
                    out.append(200)
                except Exception as exc:
                    out.append(getattr(exc, "status_code", repr(exc)))
            return out

        assert await m._bound(on, lambda db: tries(db, None)) == [200, 200]
        assert await m._bound(on, lambda db: tries(db, "mcp")) == [403, 403]

    async def test_no_walk_enters_a_personal_tree(self, on):
        """A stray ``org`` grant on a personal root, and a personal child of an
        open space, open nothing. Read as the owner role too, which has no RLS."""
        t = m._tree(on)
        root = on.seeder.project("Mine")
        on.seeder.one("UPDATE pm_projects SET personal_owner = :o WHERE id ="
                      " CAST(:p AS uuid) RETURNING id", o=m.OWNER_P, p=root)
        m._grant(on, root, "org")
        child = m._sub(on, "Mine below", t.top, personal_owner=m.OWNER_P)
        user = SimpleNamespace(organization_id=on.org)
        opened = await m._bound(on, lambda db: m._a().open_projects(db, user))
        assert t.sub in opened and root not in opened and child not in opened

    async def test_no_walk_enters_a_sealed_tree(self, on):
        """A sealed root with an ``org`` grant, and a sealed child of an open space."""
        t = m._tree(on)
        root = on.seeder.project("Sealed top")
        m._grant(on, root, "org")
        child = m._sub(on, "Sealed below", t.top)
        for pid in (root, child):
            on.seeder.one("UPDATE pm_projects SET sealed_at = now() WHERE id ="
                          " CAST(:p AS uuid) RETURNING id", p=pid)
        user = SimpleNamespace(organization_id=on.org)
        opened = await m._bound(on, lambda db: m._a().open_projects(db, user))
        assert t.sub in opened and not {root, child} & set(opened)


@m._DB_GATE
class TestTheSwitch:
    async def test_the_switch_is_for_a_person_who_sees_each_project(self, on, reader):
        assert (await _tree_of(on, reader))["scope"] == "mine"
        assert "scope" not in await _tree_of(on, m.PADMIN)
        r = await m._as(on, m.PADMIN, "PUT", "/my/scope", {"scope": "all"})
        assert r.status_code == 403
        for scope in ("all", "mine", "all"):
            r = await m._as(on, reader, "PUT", "/my/scope", {"scope": scope})
            assert r.status_code == 200, r.text
            assert (await _tree_of(on, reader))["scope"] == scope
        assert (await m._as(on, reader, "PUT", "/my/scope", {"scope": "x"})).status_code == 422

    async def test_the_switch_changes_no_answer(self, on, reader):
        t = m._tree(on)
        closed = on.seeder.project("Closed")
        for scope in ("mine", "all"):
            await m._as(on, reader, "PUT", "/my/scope", {"scope": scope})
            nodes = _flat((await _tree_of(on, reader))["rows"])
            assert {t.top, t.sub, closed} <= set(nodes)
            assert nodes[closed]["my_role"] is None and not nodes[closed]["open_to_all"]


@m._DB_GATE
async def test_flag_off_has_no_join_no_leave_and_no_switch(off, reader):
    t = m._tree(off)
    tree = await _tree_of(off, m.VIEWER)
    assert "scope" not in tree and "members_on" not in tree
    assert "my_role" not in _flat(tree["rows"])[t.top]
    assert (await _join(off, m.VIEWER, t.top)).status_code == 403
    r = await m._as(off, m.MEMBER, "DELETE", f"/nodes/{t.top}/grants/{t.grants[m.MEMBER]}")
    assert r.status_code == 403
    assert (await m._as(off, reader, "PUT", "/my/scope", {"scope": "all"})).status_code == 404
