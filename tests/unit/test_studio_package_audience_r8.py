"""WS-STU SHARE-3a-1 — who can use an app, on a real database (R8, task 6699).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-3a-1.md``. Code: the route
``package_audience`` of ``routes/studio/packages.py``, ``store.read_audience``
and ``package_host/audience.py``. The hermetic twin is
``tests/unit/test_studio_package_audience.py``.

The real handlers run on a phase-4 promoted scratch database, as the
non-privileged app role, so FORCE RLS binds each statement. Org A has Owen,
who owns the app, Adam (an admin), Ana (mixed case), Ben, Cat, Sue and Rob.
Ben is in the team Sales. Gus is a guest
with no AI Studio, and Deb has a deny on it. Org B has Zed, and a team of the same slug.

Run (a PRIVATE ladder database, one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    export TENANT_LADDER_DATABASE_URL="${TENANT_LADDER_DATABASE_URL%/*}/<private db>"
    uv run pytest tests/unit/test_studio_package_audience_r8.py -v -rs

Without the database every test here SKIPS. A skip is not a pass.

**The fence of "no second rule" (R7).** :func:`_agrees` compares the answer
with ``resolve.visible_installs`` of each member, which is what the sidebar
shows. Each state case calls it.

**The mutations.** Each ran on 2026-12-24, and the test in brackets went red.

* M1. ``store._audience_sql``: drop ``AND u.status <> 'removed'``
  (``test_r8_a_removed_person_never_shows_and_a_suspended_one_is_a_count``).
* M2. Drop ``a.owner_email = :owner`` (``test_r8_only_the_owner_reads``).
* M3. Drop ``state <> 'archived'`` (``test_r8_a_paused_an_ended_and_an_archived_install``).
* M4. ``read_audience``: read ``live_version`` again after the statement
  (``test_r8_a_publish_during_the_read_never_mixes_the_versions``).
* M5. ``audience._first``: give the last install by ``order_key``
  (``test_r8_the_org_install_is_in_front_and_an_ended_one_is_not``).
* M6. ``_groups_of_org_sql``, then the join of ``app_user``, with no
  organization (``test_r8_the_statement_holds_one_org_with_no_rls``, as a
  role that bypasses RLS).
* M7. ``audience._Audience``: count each status as active (the case of M1).
* M8. ``_reason``: drop the team with no group row
  (``test_r8_a_team_that_is_gone_is_never_a_live_team``).
* M9. ``_reason``: drop the paused app (``test_r8_a_paused_app_shows_to_nobody``).
* M10. ``live`` is always true
  (``test_r8_a_paused_an_ended_and_an_archived_install``).
* M11. Drop the cap of the people (``test_r8_an_org_with_5000_people_gives_a_small_answer``).
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable, Iterator
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_auth.access import resolve_access_in_org
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from fastapi import FastAPI, HTTPException
from gateway.package_host import audience, promotion, resolve, store
from gateway.routes.studio import actions, packages
from gateway.studio import packages_store
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
_NAMES = {
    "owen": "Owen Owner",
    "adam": "Adam Admin",
    "Ana": "Ana Diaz",
    "ben": "Ben Ito",
    "cat": "Cat Moss",
    "sue": "Sue Spender",
    "rob": "Rob Gone",
    "gus": "Gus Guest",
    "deb": "Deb Denied",
    "zed": "Zed Other",
}
MAIL = {k.lower(): f"{k}.{TAG}@s3a1.test" for k in _NAMES}
OWEN, ADAM, ANA, BEN = MAIL["owen"], MAIL["adam"], MAIL["ana"], MAIL["ben"]
CAT, SUE, ROB, ZED = MAIL["cat"], MAIL["sue"], MAIL["rob"], MAIL["zed"]
GUS, DEB = MAIL["gus"], MAIL["deb"]
ROLE = f"s3a1{TAG}"
SALES = f"group:sales{TAG}"
NOT_FOUND = (404, "Not found")
STUDIO = ("feature:studio",)
_COUNTER = iter(range(10_000))


def _manifest() -> dict[str, Any]:
    return {
        "studio": 1,
        "id": f"s3a1{TAG}-app{next(_COUNTER)}",
        "name": "Site visits",
        "purpose": "Track the visits to a site.",
        "objects": [{"name": "visit", "fields": [{"key": "site", "type": "text"}]}],
        "actions": [{"id": "find", "uses": "object:visit.list"}],
    }


class _Request:
    def __init__(self, payload: Any) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    async def stream(self) -> Any:
        yield self._raw


async def _call(
    route: str,
    org: str,
    email: str,
    pid: str | None = None,
    payload: Any = None,
    grants: tuple[str, ...] = STUDIO,
    **query: Any,
) -> tuple[int, Any]:
    kwargs: dict[str, Any] = {
        "user": UserContext(
            email=email,
            role=UserRole.EMPLOYEE,
            access=build_access(list(grants)),
            organization_id=org,
        )
    }
    if pid is not None:
        kwargs["package_id"] = pid
    if payload is not None:
        kwargs["request"] = _Request(payload)
    kwargs.update(query)
    token = bind_tenant(org)
    try:
        return 200, await getattr(packages, route)(**kwargs)
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


def _run(w: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
            return await fn()

    return asyncio.run(go())


async def _publish(w: Any) -> None:
    status, got = await _call("publish", w.a, OWEN, w.pid, {})
    assert status == 200, got


async def _install(w: Any, scope: str, version: int = 1) -> str:
    async with tenant_session(w.a) as db:
        made = await store.install(
            db,
            app_id=w.pid,
            version=version,
            scope_subject=scope,
            scope_kind=scope.split(":")[0] if "@" not in scope else "private",
            installed_by=OWEN if "@" not in scope else scope,
            ends_at=None,
            contributions=[],
        )
    return made.id


async def _share(w: Any, *people: str) -> None:
    async with tenant_session(w.a) as db:
        iid = await store.private_install_id(db, app_id=w.pid, member=OWEN)
        assert iid is not None
        await promotion.share_with_people(db, install_id=iid, emails=list(people), sharer=OWEN)


def _admin(w: Any, sql: str, **params: Any) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(sql), {"p": w.pid, **params})


def _read(w: Any) -> dict[str, Any]:
    status, got = _run(w, lambda: _call("package_audience", w.a, OWEN, w.pid))
    assert status == 200, got
    json.dumps(got)  # the answer is plain JSON
    return got


@pytest.fixture
def world(promoted, monkeypatch) -> Iterator[Any]:  # noqa: F811
    p = promoted
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", f"{p.org_a},{p.org_b}")
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, pid="")
    with p.admin_engine.begin() as c:
        for key, email in MAIL.items():
            name = {k.lower(): v for k, v in _NAMES.items()}[key]
            c.execute(
                text(
                    "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                    "VALUES (:e, :n, 'employee', 'active', :org)"
                ),
                {"e": email, "n": name, "org": w.b if key == "zed" else w.a},
            )
        for org, name, member in ((w.a, "Sales", BEN), (w.b, "Other company team", ZED)):
            c.execute(
                text(
                    "INSERT INTO org_group (organization_id, slug, display_name) "
                    "VALUES (:o, :s, :n)"
                ),
                {"o": org, "s": f"sales{TAG}", "n": name},
            )
            c.execute(
                text(
                    "INSERT INTO org_group_member (group_id, user_id, organization_id) "
                    "SELECT g.id, u.id, g.organization_id "
                    "FROM org_group g, app_user u WHERE g.organization_id = :o AND g.slug = :s "
                    "AND u.email = :e"
                ),
                {"o": org, "s": f"sales{TAG}", "e": member},
            )

        # Each member of org A but Gus holds a role with AI Studio. Deb also has a deny.
        role = c.execute(
            text(
                "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) "
                "VALUES (CAST(:o AS uuid), :s, 'Studio', false, 50) RETURNING id"
            ),
            {"o": w.a, "s": ROLE},
        ).scalar_one()
        c.execute(
            text(
                "INSERT INTO org_role_permission (role_id, permission, organization_id) "
                "VALUES (:r, 'feature:studio', CAST(:o AS uuid))"
            ),
            {"r": role, "o": w.a},
        )
        c.execute(
            text(
                "INSERT INTO user_role (user_id, role_id, organization_id) "
                "SELECT id, :r, organization_id FROM app_user "
                "WHERE organization_id = CAST(:o AS uuid) AND email LIKE :e AND email <> :g"
            ),
            {"r": role, "o": w.a, "e": f"%.{TAG}@s3a1.test", "g": GUS},
        )
        c.execute(
            text(
                "INSERT INTO user_permission_override "
                "(user_id, permission, effect, organization_id) "
                "SELECT id, 'feature:studio', 'deny', organization_id FROM app_user "
                "WHERE email = :e"
            ),
            {"e": DEB},
        )

    async def setup() -> None:
        status, got = await _call("create_package", w.a, OWEN, payload=_manifest())
        assert status == 200, got
        w.pid = str(got["package"]["id"])
        await _publish(w)

    _run(w, setup)
    yield w
    with p.admin_engine.begin() as c:
        ids = [
            str(r[0])
            for r in c.execute(
                text("SELECT id FROM apps WHERE slug LIKE :t"), {"t": f"s3a1{TAG}-%"}
            ).all()
        ]
        for table, col in (
            ("app_grants", "app_id"),
            ("package_install", "app_id"),
            ("app_audit", "app_id"),
            ("studio_objects", "package_id"),
            ("app_versions", "app_id"),
            ("apps", "id"),
        ):
            c.execute(
                text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"), {"ids": ids}
            )
        c.execute(text("DELETE FROM org_group WHERE slug LIKE :s"), {"s": f"%{TAG}"})
        c.execute(text("DELETE FROM org_role WHERE slug = :s"), {"s": ROLE})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :e"), {"e": f"%.{TAG}@s3a1.test"})


async def _open(w: Any, email: str) -> tuple[int, int | None]:
    """The status and the version of the real ``GET /studio/packages/{id}``,
    with the gate of the router, for a member with the access of the rows."""
    access = await resolve_access_in_org(email, w.a)
    app = FastAPI()
    app.include_router(actions.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=email, role=UserRole.EMPLOYEE, access=access, organization_id=w.a
    )
    token = bind_tenant(w.a)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            got = await client.get(f"/studio/packages/{w.pid}")
    finally:
        release_tenant(token)
    return got.status_code, got.json()["package"].get("version") if got.is_success else None


def _agrees(w: Any, got: dict[str, Any]) -> None:
    """The answer against what each member of org A really gets: the sidebar
    (``resolve.visible_installs``) and the open route."""

    async def seen(email: str) -> Any:
        async with tenant_session(w.a) as db:
            found = [
                i for i in await resolve.visible_installs(db, viewer=email) if i.app_id == w.pid
            ]
        return found[0] if found else None

    async def go() -> dict[str, Any]:
        everybody = (ADAM, ANA, BEN, CAT, SUE, ROB, GUS, DEB)
        return {e.lower(): (await seen(e), await _open(w, e)) for e in everybody}

    named = {p["email"]: p for p in got["people"]}
    kinds = {i["scope_kind"] for i in got["installs"] if i["shows_now"]}
    copies = 0
    for email, (real, (status, version)) in _run(w, go).items():
        person = named.get(email)
        if status == 200:
            assert version == real.version, email
        if person is not None:
            # No exception: the answer says what the open route does.
            assert person["can_use"] is (status == 200), person
            assert person["version"] == version, person
            how = {"private": None if real and real.scope_subject == OWEN else "copy"}
            assert person["through"] == (
                None if status != 200 else how.get(real.scope_kind, real.scope_kind)
            ), person
            assert (person["hidden_reason"] == "no_studio") is (
                status == 403 and real is not None
            ), person
        elif real is not None and real.scope_kind == "private":
            copies += 1
        elif real is not None:
            assert real.scope_kind in kinds, (email, real)
    assert got["private_copies"] == copies


# ── 1. The installs and the people of org A only ───────────────────────────


def test_r8_the_read_names_the_teams_and_the_people_of_org_a(world) -> None:
    async def go() -> None:
        await _install(world, SALES)
        await _share(world, ANA, BEN)
        await _publish(world)

    _run(world, go)
    # A row that names a person of org B, and a consent row, share nothing.
    for subject, by in ((ZED, OWEN), (CAT, CAT), ("agent:helper", OWEN)):
        _admin(
            world,
            "INSERT INTO app_grants (organization_id, app_id, subject, role, granted_by) "
            "VALUES (:o, CAST(:p AS uuid), :s, 'use', :b)",
            o=world.a,
            s=subject,
            b=by,
        )
    got = _read(world)
    assert got["words"] == [
        "Members of the team Sales who have AI Studio can use this app.",
        "The team Sales stays on version 1. The newest version is 2.",
        "Ana Diaz can use this app.",
        "Ben Ito gets this app through a team, at the version of that team.",
    ]
    assert [
        (i["scope"], i["name"], i["version"], i["older_version"], i["state"], i["shows_now"])
        for i in got["installs"]
    ] == [("private", "You", 2, False, "active", True), (SALES, "Sales", 1, True, "active", True)]
    assert [
        (p["email"], p["name"], p["version"], p["through"], p["shared_by_you"])
        for p in got["people"]
    ] == [(ANA.lower(), "Ana Diaz", 2, None, True), (BEN, "Ben Ito", 1, "group", True)]
    for other in ("zed", "Other company", CAT, "helper"):
        assert other not in json.dumps(got)
    _agrees(world, got)


def test_r8_the_statement_holds_one_org_with_no_rls(world) -> None:
    """The superuser bypasses RLS, so only the organization in each join keeps
    org B out. The team of org B has the same slug."""

    async def share() -> None:
        await _install(world, SALES)
        await _share(world, ANA)

    _run(world, share)
    _admin(
        world,
        "INSERT INTO app_grants (organization_id, app_id, subject, role, granted_by) "
        "VALUES (:o, CAST(:p AS uuid), :s, 'use', :b)",
        o=world.a,
        s=ZED,
        b=OWEN,
    )
    with world.p.admin_engine.begin() as c:
        for org, want in ((world.a, {"Sales"}), (world.b, None)):
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            rows = c.execute(
                text(store._audience_sql()),
                {"app": world.pid, "owner": OWEN, "after": None, "page": 50, "only": None},
            ).all()
            if want is None:
                assert rows == []
            else:
                assert {r.name for r in rows if r.part == "install" and r.name} == want
                assert {r.email for r in rows if r.part == "person"} == {OWEN, ANA.lower()}


# ── 2. Who reads ───────────────────────────────────────────────────────────


def test_r8_only_the_owner_reads(world) -> None:
    async def go() -> list[tuple[int, Any]]:
        await _share(world, ANA)
        admin = ("*",)
        return [
            await _call("package_audience", world.a, ANA, world.pid),
            await _call("package_audience", world.a, ADAM, world.pid, grants=admin),
            await _call("package_audience", world.b, ZED, world.pid, grants=admin),
            # The session of org B with the address of the owner.
            await _call("package_audience", world.b, OWEN, world.pid),
            await _call("package_audience", world.a, OWEN, str(uuid.uuid4())),
        ]

    assert _run(world, go) == [NOT_FOUND] * 5
    _read(world)  # Owen holds feature:studio only
    _admin(world, "UPDATE apps SET status = 'archived' WHERE id = CAST(:p AS uuid)")
    assert _run(world, lambda: _call("package_audience", world.a, OWEN, world.pid)) == NOT_FOUND


# ── 3. The status of a person ──────────────────────────────────────────────


def test_r8_a_removed_person_never_shows_and_a_suspended_one_is_a_count(world) -> None:
    async def go() -> None:
        await _share(world, ANA, SUE, ROB)
        await _install(world, SUE)
        await _install(world, ROB)

    _run(world, go)
    for email, status in ((SUE, "suspended"), (ROB, "removed")):
        _admin(world, "UPDATE app_user SET status = :s WHERE email = :e", s=status, e=email)
    got = _read(world)
    assert [p["name"] for p in got["people"]] == ["Ana Diaz"]
    assert got["people_without_access"] == 1
    assert got["words"] == [
        "Ana Diaz can use this app.",
        "1 person has a share but no access, because the account is not active.",
    ]
    for gone in (SUE, ROB, "Sue Spender", "Rob Gone"):
        assert gone not in json.dumps(got)
    assert [i["name"] for i in got["installs"]] == ["You"]


# ── 4. The installs that do not show ───────────────────────────────────────


def test_r8_the_org_install_is_in_front_and_an_ended_one_is_not(world) -> None:
    async def go() -> None:
        await _share(world, ANA)
        await _install(world, SALES)
        world.org = await _install(world, "org")
        await _publish(world)

    _run(world, go)
    got = _read(world)
    assert got["words"][:3] == [
        "Everyone in the company who has AI Studio can use this app.",
        "Everyone stays on version 1. The newest version is 2.",
        "The team Sales has its own install, but it is hidden, because everyone in the company "
        "who has AI Studio has the app.",
    ]
    assert [(i["name"], i["hidden_reason"]) for i in got["installs"]] == [
        ("Everyone in the company", None),
        ("You", audience.IN_FRONT),
        ("Sales", audience.IN_FRONT),
    ]
    _agrees(world, got)

    _admin(
        world,
        "UPDATE package_install SET ends_at = now() - interval '1 minute' "
        "WHERE id = CAST(:i AS uuid)",
        i=world.org,
    )
    got = _read(world)
    assert [(i["name"], i["hidden_reason"]) for i in got["installs"]] == [
        ("Everyone in the company", audience.ENDED),
        ("You", None),
        ("Sales", None),
    ]
    assert got["installs"][0]["ends_at"] is not None
    assert "Members of the team Sales who have AI Studio can use this app." in got["words"]
    assert (
        "The install for everyone in the company does not show now, because its end date passed."
    ) in got["words"]
    _agrees(world, got)


def test_r8_a_paused_an_ended_and_an_archived_install(world) -> None:
    async def go() -> None:
        await _share(world, ANA)
        world.sales = await _install(world, SALES)

    _run(world, go)

    async def pause_one() -> None:
        async with tenant_session(world.a) as db:
            await store.pause_install(db, install_id=world.sales)

    _run(world, pause_one)
    got = _read(world)
    assert (got["installs"][1]["state"], got["installs"][1]["hidden_reason"]) == (
        "paused",
        audience.INSTALL_PAUSED,
    )
    assert "The install for the team Sales does not show now, because it is paused." in got["words"]
    _agrees(world, got)

    # The end date of the own install closes each share.
    _admin(
        world,
        "UPDATE package_install SET ends_at = now() - interval '1 minute' "
        "WHERE app_id = CAST(:p AS uuid) AND scope_kind = 'private'",
    )
    got = _read(world)
    assert (got["people"][0]["can_use"], got["people"][0]["hidden_reason"]) == (
        False,
        audience.ENDED,
    )
    _agrees(world, got)

    _admin(
        world,
        "UPDATE package_install SET state = 'archived', archived_at = now() "
        "WHERE app_id = CAST(:p AS uuid)",
    )
    got = _read(world)
    assert (got["installs"], got["people"], got["words"]) == (
        [],
        [],
        ["Nobody else can use this app."],
    )


def test_r8_a_paused_app_shows_to_nobody(world) -> None:
    async def go() -> None:
        await _share(world, ANA)
        await _install(world, "org")
        async with tenant_session(world.a) as db:
            await packages_store.pause_package(db, ADAM, world.pid)

    _run(world, go)
    got = _read(world)
    assert got["paused"] is True
    assert got["words"] == [
        "This app is paused, so nobody can use it now.",
        "It is shared with everyone in the company.",
        "It is also shared with Ana Diaz.",
    ]
    assert {i["hidden_reason"] for i in got["installs"]} == {audience.APP_PAUSED}
    _agrees(world, got)


def test_r8_a_team_that_is_gone_is_never_a_live_team(world) -> None:
    _run(world, lambda: _install(world, SALES))
    # The team of org B keeps the slug, and it never lends its name.
    _admin(
        world,
        "DELETE FROM org_group WHERE organization_id = :o AND slug = :s",
        o=world.a,
        s=SALES.removeprefix("group:"),
    )
    got = _read(world)
    assert got["words"] == [
        "Nobody else can use this app.",
        "1 install was for a team that is gone, so nobody uses it.",
    ]
    assert (got["installs"][1]["name"], got["installs"][1]["hidden_reason"]) == (
        "A team that is gone",
        audience.TEAM_GONE,
    )
    _agrees(world, got)


def test_r8_a_guest_and_a_denied_member_cannot_use_a_share(world) -> None:
    """The open route refuses both of them. A role with AI Studio for Gus then
    opens the app, and the next read says so."""
    _run(world, lambda: _share(world, ANA, GUS, DEB))
    got = _read(world)
    assert [p["name"] for p in got["people"]] == ["Ana Diaz", "Deb Denied", "Gus Guest"]
    assert got["words"] == [
        "Ana Diaz can use this app.",
        "Deb Denied and Gus Guest have a share, but cannot open it without AI Studio.",
    ]
    assert [p["can_use"] for p in got["people"]] == [True, False, False]
    _agrees(world, got)
    _admin(
        world,
        "INSERT INTO user_role (user_id, role_id, organization_id) SELECT u.id, r.id, "
        "u.organization_id FROM app_user u, org_role r WHERE u.email = :e AND r.slug = :s",
        e=GUS,
        s=ROLE,
    )
    got = _read(world)
    assert [p["can_use"] for p in got["people"]] == [True, False, True]
    _agrees(world, got)


def test_r8_a_repair_pin_is_no_share_and_decides_the_version(world) -> None:
    """Cat holds a pin that Owen never shared. Ana holds a pin and a share."""

    async def go() -> None:
        await _install(world, CAT)
        await _install(world, ANA.lower())
        await _share(world, ANA)
        await _publish(world)

    _run(world, go)
    # The pin of Ana is older than the install of Owen, so it is in front.
    _admin(
        world,
        "UPDATE package_install SET created_at = created_at - interval '1 day' "
        "WHERE scope_subject = :e AND app_id = CAST(:p AS uuid)",
        e=ANA.lower(),
    )
    got = _read(world)
    copy = "1 person keeps a private copy of this app, which you did not share."
    mine = "Ana Diaz uses a private copy of this app, and not the one that you shared."
    assert got["words"] == [mine, copy]
    assert [(p["name"], p["version"]) for p in got["people"]] == [("Ana Diaz", 1)]
    _agrees(world, got)
    for sql in (
        "UPDATE app_user SET status = 'suspended' WHERE email = :e",
        "UPDATE package_install SET ends_at = now() - interval '1 minute' "
        "WHERE scope_subject = :e AND app_id = CAST(:p AS uuid)",
    ):
        _admin(world, sql, e=CAT)
        got = _read(world)
        assert got["words"] == [mine]
        assert (got["people_without_access"], got["private_copies"]) == (0, 0)
        assert CAT not in json.dumps(got) and "Cat Moss" not in json.dumps(got)
        _admin(world, "UPDATE app_user SET status = 'active' WHERE email = :e", e=CAT)
    _run(world, lambda: _install(world, "org"))
    assert "Cat" not in json.dumps(_read(world))


def test_r8_a_person_and_a_team_with_no_name(world) -> None:
    async def go() -> None:
        await _share(world, ANA)
        await _install(world, SALES)

    _run(world, go)
    _admin(world, "UPDATE org_group SET display_name = '  ' WHERE slug LIKE :s", s=f"%{TAG}")
    for name in (None, "   ", ANA):
        _admin(world, "UPDATE app_user SET display_name = :n WHERE email = :e", n=name, e=ANA)
        got = _read(world)
        assert got["words"] == [
            "Members of a team with no name who have AI Studio can use this app.",
            "A person with no name can use this app.",
        ]
        assert (got["people"][0]["name"], got["people"][0]["email"]) == (None, ANA.lower())


def test_r8_the_slug_of_a_team_folds_as_in_the_sidebar(world) -> None:
    async def go() -> None:
        await _share(world, BEN)
        await _install(world, SALES)
        await _publish(world)

    _run(world, go)
    _admin(
        world,
        "UPDATE org_group SET slug = upper(slug) WHERE organization_id = :o AND slug LIKE :s",
        o=world.a,
        s=f"%{TAG}",
    )
    got = _read(world)
    assert (got["people"][0]["version"], got["people"][0]["through"]) == (1, "group")
    _agrees(world, got)
    _admin(world, "UPDATE org_group SET slug = lower(slug) WHERE slug ILIKE :s", s=f"%{TAG}")


# ── 5. One snapshot, and a big org ─────────────────────────────────────────


def test_r8_a_publish_during_the_read_never_mixes_the_versions(world) -> None:
    """A publish commits after EACH statement of the read. A publish moves the
    live version and the own install together, so the two must agree."""
    published: list[int] = []

    async def go() -> Any:
        async with tenant_session(world.a) as db:

            class _Db:
                async def execute(self, *a: Any, **k: Any) -> Any:
                    got = await db.execute(*a, **k)
                    await asyncio.create_task(_publish(world))
                    published.append(1)
                    return got

            return await store.read_audience(_Db(), app_id=world.pid, owner=OWEN)

    rows = _run(world, go)
    [own] = rows.installs
    assert rows.live_version == own.version == len(published) == 2
    assert _read(world)["live_version"] == 1 + len(published)


def test_r8_an_org_with_5000_people_gives_a_small_answer(world) -> None:
    with world.p.admin_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "SELECT 'p' || n || :tail, 'Person ' || lpad(n::text, 4, '0'), 'employee', 'active', "
                ":o FROM generate_series(1, 5000) n"
            ),
            {"tail": f".{TAG}@s3a1.test", "o": world.a},
        )
        c.execute(
            text(
                "INSERT INTO app_grants (organization_id, app_id, subject, role, granted_by) "
                "SELECT :o, CAST(:p AS uuid), 'p' || n || :tail, 'use', :by "
                "FROM generate_series(1, 5000) n"
            ),
            {"tail": f".{TAG}@s3a1.test", "o": world.a, "p": world.pid, "by": OWEN},
        )
        # Half of the people are in the team too.
        c.execute(
            text(
                "INSERT INTO org_group_member (group_id, user_id, organization_id) "
                "SELECT g.id, u.id, g.organization_id FROM org_group g, app_user u "
                "WHERE g.organization_id = :o AND g.slug = :s AND u.organization_id = :o "
                "AND u.display_name LIKE 'Person %' AND u.display_name > 'Person 2500'"
            ),
            {"o": world.a, "s": f"sales{TAG}"},
        )
    _give_studio(world)
    _run(world, lambda: _install(world, SALES))
    got = _read(world)
    assert got["words"][-1] == "4950 other people have a share, and are not on this page."
    assert (len(got["people"]), got["people_more"]) == (store.AUDIENCE_PAGE, 4950)
    assert got["people"][0]["email"].startswith("p1.")
    assert len(json.dumps(got)) < 20_000
    assert _read(world) == got


def _give_studio(world: Any) -> None:
    """The role with AI Studio, for each bulk member."""
    _admin(
        world,
        "INSERT INTO user_role (user_id, role_id, organization_id) SELECT u.id, r.id, "
        "u.organization_id FROM app_user u, org_role r "
        "WHERE u.display_name LIKE 'Person %' AND r.slug = :s",
        s=ROLE,
    )


def _many(world: Any, people: int, teams: int) -> None:
    """*people* shared members of org A, each in each of *teams* teams that hold
    the app."""
    tail = {"tail": f".{TAG}@s3a1.test", "o": world.a, "p": world.pid, "n": people, "t": teams}
    with world.p.admin_engine.begin() as c:
        for sql in (
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "SELECT 'p' || n || :tail, 'Person ' || n, 'employee', 'active', CAST(:o AS uuid) "
            "FROM generate_series(1, :n) n",
            "INSERT INTO app_grants (organization_id, app_id, subject, role, granted_by) "
            f"SELECT CAST(:o AS uuid), CAST(:p AS uuid), 'p' || n || :tail, 'use', '{OWEN}' "
            "FROM generate_series(1, :n) n",
            "INSERT INTO org_group (organization_id, slug, display_name) "
            f"SELECT CAST(:o AS uuid), 't' || n || '{TAG}', 'Team ' || n "
            "FROM generate_series(1, :t) n",
            "INSERT INTO org_group_member (group_id, user_id, organization_id) "
            "SELECT g.id, u.id, g.organization_id FROM org_group g, app_user u "
            "WHERE g.organization_id = CAST(:o AS uuid) AND g.display_name LIKE 'Team %' "
            "AND u.organization_id = g.organization_id AND u.display_name LIKE 'Person %'",
            "INSERT INTO package_install (organization_id, app_id, version, scope_kind, "
            "scope_subject, installed_by) SELECT CAST(:o AS uuid), CAST(:p AS uuid), 1, 'group', "
            f"'group:t' || n || '{TAG}', '{OWEN}' FROM generate_series(1, :t) n",
        ):
            c.execute(text(sql), {k: v for k, v in tail.items() if f":{k}" in sql})
    _give_studio(world)


def test_r8_the_pages_give_each_person_once(world) -> None:
    _many(world, 120, 3)
    _run(world, lambda: _install(world, CAT))  # a pin takes no place on a page

    async def page(after: str | None) -> tuple[int, Any]:
        return await _call("package_audience", world.a, OWEN, world.pid, after=after)

    seen: list[str] = []
    after, teams = None, None
    for size, more in ((50, 70), (50, 20), (20, 0)):
        status, got = _run(world, lambda at=after: page(at))
        assert status == 200, got
        assert (len(got["people"]), got["people_more"]) == (size, more)
        # The teams read the same on each page. The names are of this page only.
        assert teams in (None, got["words"][0])
        teams, after = got["words"][0], got["next_after"]
        rest = f"{120 - size} other people have a share, and are not on this page."
        assert rest in got["words"]
        mine = sorted(p["name"] for p in got["people"])
        assert got["words"][1].startswith(f"{', '.join(mine[:5])} and {size - 5} more people get")
        seen += [p["email"] for p in got["people"]]
        assert {p["through"] for p in got["people"]} == {"group"}
        if more == 70:
            # The last person of the page loses the share. The next page still follows.
            gone = got["people"][-1]["email"]
    assert after is None and seen == sorted(set(seen)) and len(seen) == 120
    status, got = _run(world, lambda: page(None))
    _admin(world, "DELETE FROM app_grants WHERE subject = :e", e=gone)
    status, got = _run(world, lambda: page(got["next_after"]))
    assert status == 200 and [p["email"] for p in got["people"]] == seen[50:100]
    # The id of a member of org B, an unknown id, and an owner of nothing.
    with world.p.admin_engine.connect() as c:
        zed = c.execute(text("SELECT CAST(id AS text) FROM app_user WHERE email = :e"), {"e": ZED})
        zed_id = zed.scalar_one()
    for bad in (zed_id, str(uuid.uuid4()), "p1@s3a1.test"):
        assert _run(world, lambda at=bad: page(at))[0] == 422
    assert (
        _run(world, lambda: _call("package_audience", world.a, ANA, world.pid, after=zed_id))
        == NOT_FOUND
    )


def test_r8_the_plan_holds_with_no_statistics(world) -> None:
    """Soon after an import the tables have no statistics. No part of the read
    may then scan the memberships once for each person or each team. No case of
    this file runs ANALYZE, because this case is then green without the plan."""
    _many(world, 300, 20)
    query = {"app": world.pid, "owner": OWEN, "after": None, "page": store.AUDIENCE_PAGE, "only": None}

    async def go() -> str:
        async with tenant_session(world.a) as db:
            await db.execute(text(store._AUDIENCE_PLAN_SQL))
            sql = "EXPLAIN (ANALYZE, TIMING OFF) " + store._audience_sql()
            return "\n".join(r[0] for r in (await db.execute(text(sql), query)).all())

    plan = _run(world, go)
    scans = [
        line for line in plan.splitlines() if "on org_group_member" in line or "app_user au" in line
    ]
    assert "Nested Loop" not in plan and "JIT:" not in plan, plan
    assert len(scans) >= 2 and all("loops=1)" in line for line in scans), plan


def test_r8_the_pooled_connection_keeps_its_settings(world, monkeypatch) -> None:
    """asyncpg looks a new type up once for each connection, and it then writes
    ``jit`` for the SESSION. So the read must start no lookup. One pooled
    connection with a new type cache serves each call of this case."""
    asyncpg = pytest.importorskip("asyncpg")
    lookups: list[Any] = []
    real = asyncpg.Connection._introspect_types

    async def spy(self: Any, typeoids: Any, timeout: Any) -> Any:
        lookups.append(typeoids)
        return await real(self, typeoids, timeout)

    async def state() -> list[tuple[Any, ...]]:
        async with tenant_session(world.a) as db:
            rows = await db.execute(
                text(
                    "SELECT pg_backend_pid(), name, setting, source FROM pg_settings "
                    "WHERE name IN ('jit', 'enable_nestloop') ORDER BY name"
                )
            )
            return [tuple(r) for r in rows.all()]

    async def go() -> None:
        await _share(world, ANA, BEN)
        await _install(world, SALES)

    async def calls() -> None:
        before = await state()
        assert [r[2] for r in before] == ["on", "on"]  # else the case proves nothing
        monkeypatch.setattr(asyncpg.Connection, "_introspect_types", spy)
        for after, status in ((None, 200), (str(uuid.uuid4()), 422), (None, 200)):
            got = await _call("package_audience", world.a, OWEN, world.pid, after=after)
            assert got[0] == status, got
            assert await state() == before
        assert lookups == []

    _run(world, go)
    _run(world, calls)


def test_r8_many_people_in_many_teams_give_few_rows(world) -> None:
    """The people of the page get each team, and each other person gets one."""
    _many(world, 1000, 20)

    async def go() -> Any:
        async with tenant_session(world.a) as db:
            return await store.read_audience(db, app_id=world.pid, owner=OWEN)

    rows = _run(world, go)
    assert sorted({len(p.teams) for p in rows.people if p.shared}) == [1, 20]
    assert sum(len(p.teams) == 20 for p in rows.people) == store.AUDIENCE_PAGE
    got = _read(world)
    assert {p["through"] for p in got["people"]} == {"group"}
    assert "45 more people get this app through a team" in " ".join(got["words"])


def test_r8_the_read_writes_nothing(world) -> None:
    def state() -> Any:
        with world.p.admin_engine.connect() as c:
            return c.execute(
                text(
                    "SELECT (SELECT count(*) FROM app_audit WHERE app_id = CAST(:p AS uuid)), "
                    "(SELECT string_agg(xmin::text, ',') FROM package_install "
                    "WHERE app_id = CAST(:p AS uuid))"
                ),
                {"p": world.pid},
            ).one()

    before = state()
    _read(world)
    assert state() == before
