"""WS-STU SHARE-1g-1: the server half of "Who can use this app", on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-1g-1.md`` (task 6601). Code:
``package_host/role_facts.py``, ``audience.role_reach``, ``store.set_role_map`` and
the two routes ``/studio/packages/{id}/install/roles``.

The real handlers run on a phase-4 promoted scratch database as the app role. The
world is the one of ``test_studio_package_audience_r8.py``. The ``reach`` cases call
the real open route, and no case copies a rule. The cases of ``can`` are in
``test_studio_install_rights_r8.py``.

Without the database every test here SKIPS. A skip is not a pass::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private db>
    uv run pytest tests/unit/test_studio_install_roles_r8.py -v -rs
"""

from __future__ import annotations

import asyncio
import json
import random
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import structlog
from acb_auth import AgentScope, UserContext, UserRole, build_access
from acb_auth.roles import SandboxScope
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import EDITOR
from fastapi import HTTPException
from gateway.package_host import resolve, role_facts, store
from gateway.routes.studio import packages
from sqlalchemy import text

from tests.unit import test_studio_package_audience_r8 as aud
from tests.unit import test_studio_package_viewer_r8 as vr
from tests.unit.test_studio_package_audience_r8 import (  # noqa: F401
    _DB_GATE,
    ANA,
    BEN,
    CAT,
    DEB,
    GUS,
    OWEN,
    ROB,
    SALES,
    SUE,
    TAG,
    ZED,
    _admin,
    _run,
    app_engine,
    promoted,
    world,
)

pytestmark = _DB_GATE

ANA_LOW = ANA.lower()
#: A second team of org A, with no member at first.
ENG = f"group:eng{TAG}"


async def _route(w: Any, method: str, pid: str, *, email: str = OWEN, org: str = "",
                 grants: tuple[str, ...] = vr.PUBLISHER, scope: str = "private",
                 body: Any = None, **who: Any) -> tuple[int, Any]:
    org = org or w.a
    user = UserContext(**{"email": email, "role": UserRole.EMPLOYEE,
                          "access": build_access(list(grants)), "organization_id": org, **who})
    token = bind_tenant(org)
    try:
        if method == "GET":
            got = await packages.read_install_roles(package_id=pid, scope=scope, user=user)
        else:
            got = await packages.set_install_roles(
                package_id=pid, request=aud._Request(body), user=user)
        return 200, json.loads(json.dumps(got))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _get(w: Any, pid: str, scope: str = "private", **kw: Any) -> Any:
    status, got = await _route(w, "GET", pid, scope=scope, **kw)
    assert status == 200, got
    return got


async def _put(w: Any, pid: str, role_map: Any, scope: str = "private", *,
               email: str = OWEN, **more: Any) -> tuple[int, Any]:
    return await _route(w, "PUT", pid, email=email,
                        body={"scope": scope, "role_map": role_map, **more})


def _stored(w: Any, pid: str) -> dict[str, Any]:
    """Each stored map of the app, by the kind of its install, as the superuser."""
    with w.p.admin_engine.connect() as c:
        return {r[0]: r[1] for r in c.execute(text(
            "SELECT scope_kind, role_map FROM package_install WHERE app_id = "
            "CAST(:p AS uuid)"), {"p": pid}).all()}


def _audits(w: Any, pid: str) -> list[Any]:
    with w.p.admin_engine.connect() as c:
        return [r[0] for r in c.execute(text(
            "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
            "AND detail->>'op' = 'package.roles' ORDER BY id"), {"p": pid}).all()]


@pytest.fixture
def aworld(world, monkeypatch):  # noqa: F811
    """The world of the audience, with the flag of the roles on for org A, and the
    private install of Owen at version 1."""
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", world.a)
    _admin(world, "INSERT INTO org_group (organization_id, slug, display_name) VALUES "
                  "(CAST(:o AS uuid), :s, 'Engineers')", o=world.a, s=ENG.removeprefix("group:"))
    return world


# ── The guard of a save ────────────────────────────────────────────────────


def test_r8_of_two_saves_from_one_read_the_second_writes_nothing(aworld) -> None:
    w = aworld

    async def go() -> Any:
        read = await _get(w, w.pid)
        first = await _put(w, w.pid, {EDITOR: [ANA]}, based_on=read["map_hash"])
        late = [await _put(w, w.pid, m, based_on=read["map_hash"])
                # A stale save says so also for a map that the store refuses.
                for m in ({EDITOR: [CAT]}, None, {"ghost": [ANA]}, {EDITOR: "x"}, {EDITOR: [ZED]})]
        again = await _get(w, w.pid)
        return read, first, late, again, await _put(
            w, w.pid, {EDITOR: [CAT]}, based_on=again["map_hash"])

    read, first, late, again, last = _run(w, go)
    assert first[0] == 200 and first[1] == again and again["map_hash"] != read["map_hash"]
    for status, got in late:
        assert status == 409 and got["code"] == "roles_changed" and "@" not in json.dumps(got), got
    assert last[0] == 200 and last[1]["role_map"] == {EDITOR: [CAT]}
    assert _stored(w, w.pid) == {"private": {EDITOR: [CAT]}} and len(_audits(w, w.pid)) == 2


def test_r8_two_saves_at_the_same_time_give_one_409(aworld) -> None:
    w = aworld

    async def go() -> list[Any]:
        out = []
        for _ in range(8):
            read = await _get(w, w.pid)
            wants = [{EDITOR: [ANA_LOW, BEN]}, {EDITOR: [CAT]}, None]
            wants = [m for m in wants if (m or {}) != read["role_map"]]
            got = await asyncio.gather(*(
                _put(w, w.pid, m, based_on=read["map_hash"]) for m in wants))
            assert sorted(s for s, _ in got) == [200] + [409] * (len(wants) - 1), got
            [won] = [m or {} for m, (s, _) in zip(wants, got, strict=True) if s == 200]
            out.append((won, (await _get(w, w.pid))["role_map"]))
        return out

    rounds = _run(w, go)
    assert all(won == now for won, now in rounds), rounds
    assert len(_audits(w, w.pid)) == 8


def test_r8_a_save_with_no_based_on_works_as_before_and_a_bad_one_is_422(aworld) -> None:
    w = aworld

    async def go() -> Any:
        read = await _get(w, w.pid)
        plain = [await _put(w, w.pid, {EDITOR: [e]}) for e in (ANA, CAT)]
        bad = [await _put(w, w.pid, None, based_on=b)
               for b in (None, "", "x", 7, False, [], read["map_hash"][:-1], "g" * 64)]
        return plain, bad

    plain, bad = _run(w, go)
    assert [s for s, _ in plain] == [200, 200]
    for status, got in bad:
        assert status == 422 and got["errors"][0]["path"] == "$.based_on", got
    assert _stored(w, w.pid) == {"private": {EDITOR: [CAT]}}


@pytest.mark.parametrize("move", ["unshare", "removal", "upgrade", "scope"])
def test_r8_what_moves_between_the_read_and_the_save_gives_409(aworld, move: str) -> None:
    """The unshare and the removal take a person out of the map. The upgrade moves the
    version, also when the map stays. The hash of one scope is no hash of another."""
    w = aworld

    async def go() -> Any:
        await aud._share(w, ANA)
        await aud._install(w, SALES)
        scope = SALES if move == "upgrade" else "private"
        assert (await _put(w, w.pid, {EDITOR: [ANA, CAT]}, scope))[0] == 200
        read = await _get(w, w.pid, scope)
        if move == "unshare":
            token = bind_tenant(w.a)
            try:
                await packages.unshare_package(package_id=w.pid, email=ANA, user=UserContext(
                    email=OWEN, role=UserRole.EMPLOYEE, organization_id=w.a,
                    access=build_access(list(vr.PUBLISHER))))
            finally:
                release_tenant(token)
        elif move == "removal":
            async with tenant_session(w.a) as db:
                await store.end_removed_member(db, member=ANA)
        elif move == "upgrade":
            await aud._publish(w)
            async with tenant_session(w.a) as db:
                found = await store.install_at_scope(
                    db, app_id=w.pid, scope_kind="group", scope_subject=SALES)
                await db.execute(text("UPDATE package_install SET version = 2 WHERE id = "
                                      "CAST(:i AS uuid)"), {"i": found.id})
        else:  # The same map at the same version, on the install of the team.
            scope = SALES
            assert (await _put(w, w.pid, read["role_map"], scope))[0] == 200
        before = _stored(w, w.pid)
        return before, await _put(w, w.pid, {EDITOR: [ANA]}, scope, based_on=read["map_hash"])

    before, (status, got) = _run(w, go)
    assert status == 409 and got["code"] == "roles_changed", got
    assert _stored(w, w.pid) == before


# ── Who gets the role ──────────────────────────────────────────────────────

PEOPLE = (ANA, BEN, CAT, SUE, GUS, DEB)


async def _wins(w: Any, email: str) -> tuple[str | None, bool]:
    """The install that the sidebar shows to *email*, and if the REAL open route gives
    the app. It asks no code of this slice."""
    async with tenant_session(w.a) as db:
        found = [i for i in await resolve.visible_installs(db, viewer=email) if i.app_id == w.pid]
    return (found[0].id if found else None), (await aud._open(w, email))[0] == 200


async def _ids(w: Any) -> dict[str, str]:
    async with tenant_session(w.a) as db:
        rows = (await db.execute(text(
            "SELECT CASE WHEN scope_kind = 'private' AND scope_subject = :o THEN 'private' "
            "ELSE scope_subject END, CAST(id AS text) FROM package_install "
            "WHERE app_id = CAST(:p AS uuid)"), {"p": w.pid, "o": OWEN})).all()
    return {r[0]: r[1] for r in rows}


def _members(w: Any, subject: str) -> set[str]:
    """The active people of a team or of org A, and never the owner, as the superuser."""
    of = ("AND u.id IN (SELECT m.user_id FROM org_group_member m JOIN org_group g ON "
          "g.id = m.group_id WHERE g.organization_id = u.organization_id AND g.slug = :s)")
    with w.p.admin_engine.connect() as c:
        return {r[0] for r in c.execute(text(
            "SELECT u.email FROM app_user u WHERE u.organization_id = CAST(:o AS uuid) AND "
            f"u.status = 'active' AND u.email <> :w {'' if subject == 'org' else of}"),
            {"o": w.a, "w": OWEN, **({} if subject == "org" else {
                "s": subject.removeprefix("group:")})}).all()}


async def _agrees(w: Any, scope: str) -> dict[str, Any]:
    """The reach of the map at *scope*, after a compare with the real open route: each
    person, and the count of each team and of the org."""
    got, ids = await _get(w, w.pid, scope), await _ids(w)
    crowd = {s: _members(w, s) for s in got["reach"] if "@" not in s}
    gets = {e for e in set().union(*crowd.values()) if await _wins(w, e) == (ids[scope], True)}
    for subject, some in crowd.items():
        said = got["reach"][subject]
        assert (said["gets"], said["people"]) == (len(some & gets), len(some)), (subject, said)
        assert said["opens"] is bool(some & gets) is (said["reason"] is None), (subject, said)
        assert "studio" not in said
    for email in PEOPLE:
        said = got["reach"][email.lower()]
        wins, opens = await _wins(w, email)
        assert said["opens"] is (opens and wins == ids[scope]), (scope, email, said, wins, opens)
        assert said["opens"] is (said["reason"] is None), said
        # The right to AI Studio stands beside each reason.
        assert said["studio"] is (None if said["reason"] == "not_active"
                                  else email not in (GUS, DEB)), said
    return got["reach"]


async def _map_all(w: Any, scope: str) -> None:
    status, got = await _put(w, w.pid, {EDITOR: [*PEOPLE, OWEN, SALES, ENG, "org"]}, scope)
    assert status == 200, got


def _why(reach: dict[str, Any]) -> dict[str, str | None]:
    names = {ANA_LOW: "ana", BEN: "ben", CAT: "cat", SUE: "sue", GUS: "gus", DEB: "deb",
             OWEN: "owen", SALES: "sales", ENG: "eng", "org": "org"}
    return {names[s]: one["reason"] for s, one in reach.items()}


def test_r8_the_reach_says_who_gets_the_role_and_why_not(aworld) -> None:
    w = aworld
    _admin(w, "UPDATE app_user SET status = 'suspended' WHERE email = :e", e=SUE)

    async def go() -> list[Any]:
        await aud._share(w, ANA, GUS)
        await _map_all(w, "private")
        out = [_why(await _agrees(w, "private"))]
        await aud._install(w, SALES)
        await _map_all(w, SALES)
        out += [_why(await _agrees(w, SALES)), _why(await _agrees(w, "private"))]
        w.org = await aud._install(w, "org")
        await _map_all(w, "org")
        out += [_why(await _agrees(w, "org")), _why(await _agrees(w, SALES))]
        async with tenant_session(w.a) as db:
            await store.pause_install(db, install_id=w.org)
        return [*out, _why(await _agrees(w, "org")), _why(await _agrees(w, SALES))]

    alone, team, private, org, hidden, paused, free = _run(w, go)
    same = {"sue": "not_active", "owen": "owner"}
    assert alone == {"ana": None, "ben": "no_share", "cat": "no_share", "gus": "no_studio",
                     "deb": "no_share", "sales": "no_share", "eng": "no_people", "org": None, **same}
    assert team == {"ana": "not_in_team", "ben": None, "cat": "not_in_team", "gus": "not_in_team",
                    "deb": "not_in_team", "sales": None, "eng": "no_people", "org": None, **same}
    # A share does not help Ben, because his team is in front.
    assert private == {**alone, "ben": "another_install_in_front",
                       "sales": "another_install_in_front"}
    assert org == {**dict.fromkeys(alone), "gus": "no_studio", "deb": "no_studio",
                   "eng": "no_people", **same}
    assert set(hidden.values()) == {"another_install_in_front", "not_active", "owner", "no_people"}
    assert set(paused.values()) == {"install_paused", "not_active", "owner"}
    assert free == team


def test_r8_the_reach_is_the_open_route_over_random_states(aworld) -> None:
    """Teams, shares, a pin, an end date, a pause and a second team, in random order. Each
    turn compares each person at each scope with the sidebar and the open route."""
    w = aworld
    rng = random.Random(1660)
    _admin(w, "INSERT INTO org_group_member (group_id, user_id, organization_id) SELECT g.id, "
              "u.id, g.organization_id FROM org_group g, app_user u WHERE g.slug = :s AND "
              "u.email = ANY(:e)", s=ENG.removeprefix("group:"), e=[BEN, DEB])

    seen: set[str | None] = set()

    async def go() -> None:
        await aud._share(w, ANA, BEN, DEB, CAT)
        # ENG is the older team, so it wins for Ben, who is in both.
        for scope in (ENG, SALES, "org", CAT):
            await aud._install(w, scope)
        # The pin of Cat is older than the share, so it wins for her.
        _admin(w, "UPDATE package_install SET created_at = now() - interval '9 days' WHERE "
                  "app_id = CAST(:p AS uuid) AND scope_subject = :u", u=CAT)
        for scope in ("private", ENG, SALES, "org"):
            await _map_all(w, scope)
        for _ in range(12):
            for scope in ("org", ENG, SALES, OWEN, CAT):
                state = rng.choice(("active", "active", "paused", "ended"))
                _admin(w, "UPDATE package_install SET state = :s, ends_at = CASE WHEN :e THEN "
                          "now() - interval '1 minute' END WHERE app_id = CAST(:p AS uuid) AND "
                          "scope_subject = :u", s="paused" if state == "paused" else "active",
                       e=state == "ended", u=scope)
            _admin(w, "UPDATE app_user SET status = :s WHERE email = :e", e=ANA,
                   s=rng.choice(("active", "active", "suspended", "invited")))
            _admin(w, "UPDATE apps SET paused_at = CASE WHEN :x THEN now() END WHERE id = "
                      "CAST(:p AS uuid)", x=rng.random() < 0.15)
            for scope in ("private", ENG, SALES, "org"):
                seen.update(_why(await _agrees(w, scope)).values())

    _run(w, go)
    assert seen == {None, "owner", "not_active", "no_studio", "no_share", "not_in_team",
                    "another_install_in_front", "install_paused", "ended", "app_paused"}


def test_r8_a_team_whose_people_have_an_older_install_gets_no_role(aworld) -> None:
    """The case of the verifier. Ben is the one member of Sales, and he is in Engineers
    too, whose install is older. So nobody gets the app through the install of Sales.
    Then Cat joins Sales, and Gus, who has no AI Studio."""
    w = aworld
    join = ("INSERT INTO org_group_member (group_id, user_id, organization_id) SELECT g.id, u.id, "
            "g.organization_id FROM org_group g, app_user u WHERE g.organization_id = "
            "u.organization_id AND g.slug = :s AND u.email = ANY(:e)")
    eng, sales = ENG.removeprefix("group:"), SALES.removeprefix("group:")
    _admin(w, join, s=eng, e=[BEN])

    async def go() -> list[Any]:
        await aud._install(w, ENG)
        await aud._install(w, SALES)
        await _map_all(w, SALES)
        out = [await _agrees(w, SALES)]
        _admin(w, join, s=sales, e=[GUS])
        _admin(w, "DELETE FROM org_group_member WHERE user_id = (SELECT id FROM app_user WHERE "
                  "email = :e) AND group_id = (SELECT id FROM org_group WHERE slug = :s AND "
                  "organization_id = CAST(:o AS uuid))", e=BEN, s=sales, o=w.a)
        out.append(await _agrees(w, SALES))
        _admin(w, join, s=sales, e=[CAT, OWEN])
        return [*out, await _agrees(w, SALES)]

    front, no_studio, last = _run(w, go)
    team = {"name": "Sales", "opens": False, "gets": 0, "people": 1}
    assert front[SALES] == {**team, "reason": "another_install_in_front"}
    assert front["org"] == {**team, "name": None, "reason": "not_in_team",
                            "people": len(_members(w, "org"))}
    assert no_studio[SALES] == {**team, "reason": "no_studio"} == {
        **no_studio["org"], "name": "Sales", "people": 1}
    # The owner is in no count.
    assert last[SALES] == {**team, "opens": True, "reason": None, "gets": 1, "people": 2}
    assert (last["org"]["gets"], last["org"]["people"]) == (1, len(_members(w, "org")))


def test_r8_an_archived_install_and_a_lost_team_give_nobody_a_role(aworld) -> None:
    """The store clears a map when a team goes, so the row of the lost team is a seed."""
    w = aworld

    async def go() -> Any:
        await aud._share(w, ANA)
        await _map_all(w, "private")
        _admin(w, "UPDATE package_install SET role_map = CAST(:m AS jsonb) WHERE app_id = "
                  "CAST(:p AS uuid)", m=json.dumps({EDITOR: [ANA_LOW, "group:gone", ROB]}))
        lost = (await _get(w, w.pid))["reach"]
        _admin(w, "UPDATE package_install SET state = 'archived', archived_at = now() WHERE "
                  "app_id = CAST(:p AS uuid)")
        return lost, (await _get(w, w.pid))["reach"]

    _admin(w, "UPDATE app_user SET status = 'removed' WHERE email = :e", e=ROB)
    lost, shut = _run(w, go)
    assert lost["group:gone"] == {"name": None, "opens": False, "reason": "team_gone",
                                  "gets": 0, "people": 0}
    # A removed person has no name.
    assert lost[ROB] == {"name": None, "opens": False, "reason": "not_active", "studio": None}
    assert lost[ANA_LOW]["opens"] is True
    assert (shut[ANA_LOW]["opens"], shut[ANA_LOW]["reason"]) == (False, "not_live")


# ── Who reads, and what leaves ─────────────────────────────────────────────


@pytest.mark.parametrize("bypass", [False, True])
def test_r8_no_name_of_org_b_shows(aworld, monkeypatch, bypass: bool) -> None:
    """The team of org B has the slug of Sales. With *bypass*, the engine is the
    superuser, so only the org in each statement keeps org B out."""
    w = aworld
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", "*")

    async def go() -> None:
        assert (await _put(w, w.pid, {EDITOR: [ANA, SALES]}))[0] == 200

    _run(w, go)
    # The address of org B in a stored map: the PUT refuses it, so this is a seed.
    _admin(w, "UPDATE package_install SET role_map = CAST(:m AS jsonb) WHERE app_id = "
              "CAST(:p AS uuid)", m=json.dumps({EDITOR: [ANA_LOW, SALES, ZED, "org"]}))
    _admin(w, "UPDATE org_group SET display_name = 'Zebra' WHERE organization_id = "
              "CAST(:o AS uuid)", o=w.b)
    if bypass:
        w.p = SimpleNamespace(admin_engine=w.p.admin_engine, app_url=w.p.admin_engine.url)

    async def read() -> Any:
        return await _get(w, w.pid), [
            await _route(w, m, w.pid, email=e, org=w.b, body={"scope": "private", "role_map": {}})
            for m in ("GET", "PUT") for e in (ZED, OWEN)]

    got, others = _run(w, read)
    assert {s: one["name"] for s, one in got["reach"].items()} == {
        ANA_LOW: "Ana Diaz", SALES: "Sales", ZED: None, "org": None}
    # The counts hold the people of org A only.
    assert got["reach"]["org"]["people"] == len(_members(w, "org"))
    assert got["reach"][SALES]["people"] == 1
    assert got["reach"][ZED]["reason"] == "not_active"
    assert "Zed" not in json.dumps(got) and "Zebra" not in json.dumps(got)
    assert others == [(404, "Not found")] * 4


@pytest.mark.parametrize(("who", "want"), [
    ({"agent": AgentScope(connection_id=str(uuid.uuid4()))}, 404), ({"run_agent": "helper"}, 404),
    ({"sandbox": SandboxScope(run_id="r", thread_id="t", phase="run")}, 404),
    ({"role": UserRole.AGENT}, 404), ({"grants": vr.STUDIO}, 403), ({"email": ANA}, 404)],
    ids=["agent", "run", "sandbox", "service", "no_verb", "not_the_owner"])
def test_r8_a_run_and_a_member_who_may_not_get_no_name(
    aworld, who: dict[str, Any], want: int) -> None:
    w = aworld

    async def go() -> list[Any]:
        assert (await _put(w, w.pid, {EDITOR: [CAT]}))[0] == 200
        return [await _route(w, m, w.pid, body={"scope": "private", "role_map": None}, **who)
                for m in ("GET", "PUT")]

    got = _run(w, go)
    assert [s for s, _ in got] == [want, want] and "Cat" not in json.dumps(got), got
    assert _stored(w, w.pid) == {"private": {EDITOR: [CAT]}}


def test_r8_a_name_is_one_line_and_never_an_address_and_no_log_holds_it(aworld) -> None:
    w = aworld
    for email, name in ((ANA, "Ana\n<b>x</b> " + "y" * 200), (CAT, f"Cat {ZED}")):
        _admin(w, "UPDATE app_user SET display_name = :n WHERE email = :e", n=name, e=email)
    _admin(w, "UPDATE app_user SET status = 'suspended' WHERE email = :e", e=SUE)

    async def go() -> Any:
        status, got = await _put(w, w.pid, {EDITOR: [ANA, CAT, SUE, SALES]})
        assert status == 200, got
        return await _get(w, w.pid)

    with structlog.testing.capture_logs() as logs:
        got = _run(w, go)
    reach = got["reach"]
    assert reach[ANA_LOW]["name"].startswith("Ana <b>x</b> yyy") and len(reach[ANA_LOW]["name"]) <= 80
    # The directory names no suspended person, so the owner reads the name here.
    assert reach[CAT]["name"] is None and reach[SUE]["name"] == "Sue Spender"
    said = json.dumps([logs, _audits(w, w.pid)], default=str)
    assert "studio.packages.roles" in said
    assert "@" not in said and "Sue" not in said and "Sales" not in said and SALES not in said


# ── The locks and the cost ─────────────────────────────────────────────────


def _busy(w: Any) -> bool:
    """True when a session holds the org lock of the installs."""
    with w.p.admin_engine.connect() as c:
        return not c.execute(text("SELECT pg_try_advisory_xact_lock(hashtextextended(:k, 0))"),
                             {"k": f"package_install:{w.a}"}).scalar()


def test_r8_the_read_takes_no_lock_and_no_lock_waits_for_the_facts(aworld, monkeypatch) -> None:
    w = aworld
    real, busy = role_facts.facts, []

    async def facts(*a: Any, **kw: Any) -> Any:
        busy.append(await asyncio.to_thread(_busy, w))
        return await real(*a, **kw)

    monkeypatch.setattr(role_facts, "facts", facts)

    async def go() -> None:
        async with tenant_session(w.a) as db:
            await db.execute(text("SELECT id FROM apps WHERE id = CAST(:p AS uuid) FOR UPDATE"),
                             {"p": w.pid})
            await store._lock_org(db, "a test")
            assert await asyncio.to_thread(_busy, w)
            await asyncio.wait_for(_get(w, w.pid), 10)
        assert (await _put(w, w.pid, {EDITOR: [ANA]}))[0] == 200

    _run(w, go)
    # The test itself held the lock at the read.
    assert busy == [True, False]


def test_r8_200_subjects_in_an_org_of_5000_people(aworld, monkeypatch) -> None:
    """160 people and 40 teams on one map. Each person is in the 40 teams, so the winner
    needs each team of each person, past one page of the audience. The team of the map
    is the oldest one, so it wins."""
    w = aworld
    aud._many(w, 5000, 40)
    people = [f"p{n}.{TAG}@s3a1.test" for n in range(1, 161)]
    teams = [f"group:t{n}{TAG}" for n in range(1, 41)]
    for n, team in enumerate(teams):
        _admin(w, "UPDATE package_install SET created_at = now() - make_interval(days => :d) "
                  "WHERE app_id = CAST(:p AS uuid) AND scope_subject = :s", d=100 - n, s=team)
    #: From the org lock to the first fact after the commit: the lock is free then.
    held: list[float] = []
    locked: list[float] = []
    lock, facts = store._lock_org, role_facts.facts

    async def timed_lock(*a: Any) -> None:
        await lock(*a)
        locked.append(asyncio.get_running_loop().time())

    async def timed_facts(*a: Any, **kw: Any) -> Any:
        if locked:
            held.append(asyncio.get_running_loop().time() - locked[0])
            locked.clear()
        return await facts(*a, **kw)

    monkeypatch.setattr(store, "_lock_org", timed_lock)
    monkeypatch.setattr(role_facts, "facts", timed_facts)

    async def go() -> Any:
        clock = asyncio.get_running_loop().time
        times: dict[str, float] = {}
        for scope in (teams[0], "private", teams[39]):
            start = clock()
            status, got = await _put(w, w.pid, {EDITOR: [*people, *teams]}, scope)
            times[f"put {scope[:9]}"] = clock() - start
            assert status == 200, got
        start = clock()
        got = await _get(w, w.pid, teams[0])
        times["get"] = clock() - start
        return times, got["reach"], (await _get(w, w.pid, teams[39]))["reach"], (
            await _get(w, w.pid))["reach"]

    times, first, last, private = _run(w, go)
    print("SHARE-1g-1 times", {k: round(v, 3) for k, v in times.items()},
          "locked", [round(h, 3) for h in held])
    assert len(first) == 200
    assert {first[p]["reason"] for p in people} == {None}
    assert {last[p]["reason"] for p in people} == {"another_install_in_front"}
    assert {private[p]["reason"] for p in people} == {"another_install_in_front"}
    assert first[people[7]]["name"] == "Person 8" and first[teams[3]]["name"] == "Team 4"
    # Each team has the 5,000 people, and the oldest team is the one of the first map.
    assert {(first[t]["gets"], first[t]["people"]) for t in teams} == {(5000, 5000)}
    assert {(last[t]["gets"], last[t]["reason"]) for t in teams} == {(0, "another_install_in_front")}
    assert times["get"] < 2 and len(held) == 3 and max(held) < 1, (times, held)


def test_r8_a_map_with_no_person_reads_its_teams(aworld) -> None:
    w = aworld

    async def go() -> list[Any]:
        assert (await _put(w, w.pid, {EDITOR: ["org", SALES]}))[0] == 200
        await aud._install(w, "org")
        return [(await _get(w, w.pid))["reach"], (await _put(w, w.pid, {EDITOR: ["org"]}, "org"))[1]["reach"]]

    private, org = _run(w, go)
    assert _why(private) == {"org": "another_install_in_front", "sales": "another_install_in_front"}
    # Gus and Deb have no AI Studio, and the owner does not count.
    assert org == {"org": {"name": None, "opens": True, "reason": None, "gets": 6,
                           "people": len(_members(w, "org"))}}


def test_r8_a_save_stands_when_its_facts_fail(aworld, monkeypatch) -> None:
    """The answer is 200 with the map, so the next save has the right hash. A GET still
    fails, because it has nothing else to say."""
    w = aworld
    real = role_facts.facts

    async def broken(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError(f"no plan for {ANA_LOW} Ana Diaz")

    async def go() -> Any:
        read = await _get(w, w.pid)
        monkeypatch.setattr(role_facts, "facts", broken)
        saved = await _put(w, w.pid, {EDITOR: [ANA]}, based_on=read["map_hash"])
        with pytest.raises(RuntimeError):
            await _get(w, w.pid)
        monkeypatch.setattr(role_facts, "facts", real)
        return saved, await _get(w, w.pid), await _put(
            w, w.pid, {EDITOR: [CAT]}, based_on=saved[1]["map_hash"])

    with structlog.testing.capture_logs() as logs:
        (status, saved), read, again = _run(w, go)
    assert status == 200 and saved == {**read, **dict.fromkeys(("can", "core", "changed", "reach"))}
    assert again[0] == 200 and _stored(w, w.pid) == {"private": {EDITOR: [CAT]}}
    [line] = [x for x in logs if x["event"] == "studio.packages.roles_facts_failed"]
    assert line["error"] == "RuntimeError" and "@" not in str(line) and "Ana" not in str(line)


def test_r8_an_id_of_nobody_and_a_scope_with_no_install(aworld) -> None:
    w = aworld

    async def go() -> list[Any]:
        return [await _route(w, "GET", str(uuid.uuid4())), await _route(w, "GET", w.pid, scope=SALES),
                await _route(w, "GET", w.pid, scope=ANA_LOW)]

    none, no_install, bad = _run(w, go)
    assert none == (404, "Not found") and no_install[1]["code"] == "install_not_found"
    assert bad[0] == 422 and "@" not in json.dumps(bad)
