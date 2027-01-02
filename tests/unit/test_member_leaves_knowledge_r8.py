"""Task 7546, R8: a member who leaves loses the access by address, on a REAL Postgres
with two organizations.

The REAL admin routes and the REAL Knowledge route run as the non-privileged app role,
with RLS forced. The same address holds the same access in both organizations.

Mutations, each red here:

* drop ``end_access_by_address`` from ``remove_member_rows``, from ``update_member`` or
  from ``provision_member``: ``test_a_person_who_comes_back_reads_no_old_space``, or
  ``test_a_person_whom_an_older_version_removed_gets_nothing_back``;
* drop it from ``purge_member_rows``: ``test_a_purge_ends_and_counts_the_access``;
* drop one of its statements: the same tests name the row that stays;
* drop its lock of the spaces: ``test_a_grant_that_another_request_adds_now_ends_too``.

It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from fastapi import FastAPI
from gateway.routes.admin import members as admin
from gateway.routes.knowledge import router as knowledge
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_member_remove_whatsapp_r8 import (  # noqa: F401  (fixtures by name)
    _DB_GATE,
    ADMIN,
    LEAVER,
    STAYS,
    _call,
    app_engine,
    granted,
    promoted,
    world,
)

pytestmark = _DB_GATE

#: What one address holds in one organization, by the name of the row.
ALL = {"grant": 1, "owner": 1, "reviewer": 1, "share": 1, "me": 1}
GONE = {**dict.fromkeys(ALL, 0), "me": 1}


def _space(c: Any, org: str, kind: str, owner: str | None, *grants: str) -> str:
    sid = str(uuid.uuid4())
    slug = "me" if kind == "me" else f"s-{sid[:8]}"
    c.execute(text("INSERT INTO kb_spaces (id, organization_id, slug, name, kind, owner_email) "
                   "VALUES (:i, :o, :s, 'S', :k, :w)"),
              {"i": sid, "o": org, "s": slug, "k": kind, "w": owner})
    for who in grants:
        c.execute(text("INSERT INTO kb_space_grants (organization_id, space_id, subject, level, "
                       "created_by) VALUES (:o, :i, :w, 'read', 'seed')"),
                  {"o": org, "i": sid, "w": who})
    return sid


def _page(c: Any, org: str, space: str, state: str, *reviewers: str) -> str:
    pid = str(uuid.uuid4())
    c.execute(text("INSERT INTO kb_pages (id, organization_id, space_id, title, body_md, state, "
                   "author_email, reviewers, published_at) VALUES (:i, :o, :s, 'T', 'B', :st, "
                   ":a, CAST(:r AS text[]), now())"),
              {"i": pid, "o": org, "s": space, "st": state, "a": STAYS, "r": list(reviewers)})
    return pid


@pytest.fixture()
def held(world: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:  # noqa: F811
    """LEAVER holds each kind of access in both organizations, and STAYS in A."""
    monkeypatch.setattr(get_settings(), "knowledge_enabled", True, raising=False)
    monkeypatch.setattr(get_settings(), "knowledge_orgs", "*", raising=False)
    world.pages = {}
    with world.p.admin_engine.begin() as c:
        for org in (world.a, world.b):
            shared = _space(c, org, "team", STAYS, LEAVER, STAYS, "org", "group:sales")
            owned = _space(c, org, "team", LEAVER)
            _space(c, org, "me", LEAVER)
            world.pages[org] = (
                _page(c, org, _space(c, org, "team", STAYS, LEAVER, STAYS), "published"),
                _page(c, org, owned, "published"),
                _page(c, org, shared, "draft", STAYS, LEAVER))
            art = c.execute(text(
                "INSERT INTO artifacts (organization_id, owner_email, agent_name, path, sha256, "
                "kind, title, made_by) VALUES (:o, :w, 'a', :p, 'x', 'document', 'T', 'member') "
                "RETURNING id"), {"o": org, "w": STAYS, "p": uuid.uuid4().hex}).scalar_one()
            for who in (LEAVER, STAYS):
                c.execute(text("INSERT INTO artifact_shares (organization_id, artifact_id, "
                               "subject, granted_by) VALUES (:o, :a, :s, 'seed')"),
                          {"o": org, "a": art, "s": f"user:{who}"})
                c.execute(text("INSERT INTO artifact_member (organization_id, artifact_id, "
                               "member_email, starred) VALUES (:o, :a, :m, true)"),
                          {"o": org, "a": art, "m": who})
    yield world
    with world.p.admin_engine.begin() as c:
        for table, column in (("kb_pages", "author_email"), ("artifacts", "owner_email")):
            c.execute(text(f"DELETE FROM {table} WHERE {column} IN (:a, :b)"),
                      {"a": LEAVER, "b": STAYS})
        c.execute(text("DELETE FROM kb_spaces WHERE organization_id IN (:a, :b) AND name = 'S'"),
                  {"a": world.a, "b": world.b})


def _holds(w: Any, org: str, who: str) -> dict[str, int]:
    counts = {
        "grant": "SELECT count(DISTINCT subject) FROM kb_space_grants WHERE subject = :w",
        "owner": "SELECT least(count(*), 1) FROM kb_spaces WHERE owner_email = :w AND kind <> 'me'",
        "me": "SELECT count(*) FROM kb_spaces WHERE owner_email = :w AND kind = 'me'",
        "reviewer": "SELECT count(*) FROM kb_pages WHERE :w = ANY(reviewers)",
        "share": "SELECT count(*) FROM artifact_shares WHERE subject = 'user:' || :w",
    }
    with w.p.admin_engine.connect() as c:
        return {k: c.execute(text(f"{sql} AND organization_id = CAST(:o AS uuid)"),
                             {"w": who, "o": org}).scalar_one() for k, sql in counts.items()}


async def _reads(w: Any, who: str) -> list[int]:
    """What GET of each page of org A answers to *who*, a plain member."""
    app = FastAPI()
    app.include_router(knowledge)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=who, role=UserRole.EMPLOYEE, organization_id=w.a,
        access=build_access(["feature:knowledge"], roles=["member"]))
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(w.a)
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://t") as client:
                return [(await client.get(f"/knowledge/pages/{p}")).status_code
                        for p in w.pages[w.a]]
        finally:
            release_tenant(token)


@pytest.mark.parametrize("switch", [False, True])
@pytest.mark.parametrize("door", ["DELETE", "PATCH"])
async def test_a_person_who_comes_back_reads_no_old_space(
    held: Any, monkeypatch: pytest.MonkeyPatch, door: str, switch: bool,
) -> None:
    monkeypatch.setattr(admin, "_return_mirror_on", lambda: switch)
    assert await _reads(held, LEAVER) == [200, 200, 200], "the member reads each page now"
    body = {"status": "removed"} if door == "PATCH" else None
    r = await _call(held, door, f"/admin/members/{LEAVER}", body)
    assert r.status_code == 200, r.text
    assert _holds(held, held.a, LEAVER) == GONE, "the removal itself ends the access"
    r = await _call(held, "POST", "/admin/members", {"email": LEAVER, "roles": ["member"]})
    assert r.status_code in (200, 201), r.text

    assert _holds(held, held.a, LEAVER) == GONE
    # The draft stands in a space that the whole company reads, and a draft is not shared.
    assert await _reads(held, LEAVER) == [404, 404, 404]
    assert _holds(held, held.b, LEAVER) == ALL, "the other company lost an access"
    assert _holds(held, held.a, STAYS) == {**ALL, "me": 0}, "a colleague lost an access"
    assert await _reads(held, STAYS) == [200, 404, 200]
    with held.p.admin_engine.connect() as c:
        assert set(c.execute(text("SELECT subject FROM kb_space_grants WHERE organization_id = "
                                  "CAST(:o AS uuid)"), {"o": held.a}).scalars()) == {
            STAYS, "org", "group:sales"}


async def test_an_admin_manages_the_space_that_lost_its_owner(held: Any) -> None:
    r = await _call(held, "DELETE", f"/admin/members/{LEAVER}")
    assert r.status_code == 200, r.text
    from gateway.routes.knowledge import core

    boss = UserContext(email=ADMIN, role=UserRole.EMPLOYEE, organization_id=held.a,
                       access=build_access(["feature:knowledge", "knowledge:manage"]))
    with held.p.admin_engine.connect() as c:
        sid = c.execute(text("SELECT space_id FROM kb_pages WHERE id = :p"),
                        {"p": held.pages[held.a][1]}).scalar_one()
    async with tenant_engine_scope(held.p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(held.a)
        try:
            async with tenant_session(held.a) as db:
                space = await core.load_space(db, boss, str(sid))
                assert await core.space_level(db, boss, space) == "manage"
        finally:
            release_tenant(token)


async def test_a_suspension_keeps_the_access(held: Any) -> None:
    for status in ("suspended", "active"):
        r = await _call(held, "PATCH", f"/admin/members/{LEAVER}", {"status": status})
        assert r.status_code == 200, r.text
        assert _holds(held, held.a, LEAVER) == ALL


@pytest.mark.parametrize("way", ["invite", "activate"])
async def test_a_person_whom_an_older_version_removed_gets_nothing_back(
    held: Any, way: str,
) -> None:
    with held.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_user SET status = 'removed' WHERE email = :m"), {"m": LEAVER})
    if way == "invite":
        r = await _call(held, "POST", "/admin/members", {"email": LEAVER, "roles": ["member"]})
    else:
        r = await _call(held, "PATCH", f"/admin/members/{LEAVER}", {"status": "active"})
    assert r.status_code in (200, 201), r.text
    assert _holds(held, held.a, LEAVER) == GONE
    assert _holds(held, held.b, LEAVER) == ALL


async def _purge(w: Any) -> dict[str, int]:
    async with tenant_session(w.a) as db:
        member = await admin.get_member(db, w.a, LEAVER)
        deleted, _, _ = await admin.purge_member_rows(db, w.a, member, actor_email=ADMIN)
    return deleted


async def test_a_purge_ends_and_counts_the_access(held: Any) -> None:
    async with tenant_engine_scope(held.p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(held.a)
        try:
            deleted = await _purge(held)
        finally:
            release_tenant(token)
    want = {"knowledge_grants": 2, "knowledge_spaces_owned": 1, "knowledge_reviews": 1,
            "artifact_shares": 1, "artifact_stars": 1}
    assert {k: deleted[k] for k in want} == want
    assert _holds(held, held.a, LEAVER) == GONE
    assert _holds(held, held.b, LEAVER) == ALL
    with held.p.admin_engine.connect() as c:
        left = c.execute(text("SELECT member_email, organization_id::text FROM artifact_member "
                              "WHERE member_email IN (:a, :b)"), {"a": LEAVER, "b": STAYS})
        assert sorted(map(tuple, left)) == sorted(
            [(LEAVER, held.b), (STAYS, held.a), (STAYS, held.b)])


async def test_a_grant_that_another_request_adds_now_ends_too(held: Any) -> None:
    """A manager saves a grant for the leaver, and the save is not committed yet. The
    space is not of the leaver, so only the lock of the spaces waits for the save."""
    with held.p.admin_engine.begin() as c:
        sid = _space(c, held.a, "team", STAYS)
    save = held.p.admin_engine.connect()
    try:
        save.execute(text("SELECT 1 FROM kb_spaces WHERE id = :s FOR UPDATE"), {"s": sid})
        save.execute(text("INSERT INTO kb_space_grants (organization_id, space_id, subject, "
                          "level, created_by) VALUES (:o, :s, :w, 'manage', 'seed')"),
                     {"o": held.a, "s": sid, "w": LEAVER})
        gone = asyncio.create_task(_call(held, "DELETE", f"/admin/members/{LEAVER}"))
        await asyncio.sleep(1.5)
        assert not gone.done(), "the removal did not wait for the save"
        save.commit()
        r = await asyncio.wait_for(gone, 20)
        assert r.status_code == 200, r.text
    finally:
        save.close()
    assert _holds(held, held.a, LEAVER) == GONE


async def test_a_new_page_does_not_hold_the_removal(held: Any) -> None:
    """A new page and a move of a page hold a key share lock on the space. With a
    ``FOR UPDATE`` the removal waits for it, and a move can then end in a deadlock."""
    page = held.p.admin_engine.connect()
    try:
        page.execute(text("SELECT 1 FROM kb_spaces WHERE organization_id = :o FOR KEY SHARE"),
                     {"o": held.a})
        r = await asyncio.wait_for(_call(held, "DELETE", f"/admin/members/{LEAVER}"), 10)
        assert r.status_code == 200, r.text
    finally:
        page.close()
    assert _holds(held, held.a, LEAVER) == GONE


async def test_the_audit_trail_names_each_space(held: Any) -> None:
    """No screen gives the access back, so an admin reads here what the person had. The
    row lands with the removal, in the organization of the removal."""
    r = await _call(held, "DELETE", f"/admin/members/{LEAVER}")
    assert r.status_code == 200, r.text
    with held.p.admin_engine.connect() as c:
        found = c.execute(text(
            "SELECT CAST(organization_id AS text) AS org, actor, payload FROM audit_event "
            "WHERE action = 'org.member_access_ended' AND target = :t ORDER BY at DESC LIMIT 1"),
            {"t": f"user:{LEAVER}"}).one()
        mine = {str(x) for x in c.execute(
            text("SELECT id FROM kb_spaces WHERE organization_id = :o"), {"o": held.a}).scalars()}
    assert (found.org, found.actor) == (held.a, f"user:{ADMIN}")
    had = found.payload
    assert had["knowledge_spaces_owned"] and set(had["knowledge_spaces_owned"]) <= mine
    assert had["knowledge_grants"] and {g.split(":")[0] for g in had["knowledge_grants"]} <= mine
    assert had["knowledge_reviews"] and had["artifact_shares"]


async def test_a_save_of_the_grants_and_a_removal_end_with_no_deadlock(held: Any) -> None:
    """The save holds the space before its grants, as the removal does."""
    with held.p.admin_engine.connect() as c:
        sid = c.execute(text("SELECT space_id FROM kb_pages WHERE id = :p"),
                        {"p": held.pages[held.a][0]}).scalar_one()
    app = FastAPI()
    app.include_router(knowledge)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=ADMIN, role=UserRole.EMPLOYEE, organization_id=held.a,
        access=build_access(["feature:knowledge", "knowledge:manage"]))
    body = {"grants": [{"subject": LEAVER, "level": "read"}, {"subject": STAYS, "level": "read"}]}
    async with tenant_engine_scope(held.p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(held.a)
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://t") as client:
                saves = [client.put(f"/knowledge/spaces/{sid}/grants", json=body)
                         for _ in range(6)]
                got = await asyncio.gather(*saves[:3], _purge(held), *saves[3:])
        finally:
            release_tenant(token)
    assert [r.status_code for i, r in enumerate(got) if i != 3] == [200] * 6, got
