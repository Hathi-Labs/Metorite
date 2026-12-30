"""WS-STU SHARE-3a-3a — the check of a share, on a real database (R8, task 6701).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-3a-3.md``. Code:
``package_host/share_check.py`` and ``check_share``, ``share_package`` and
``unshare_package`` of ``routes/studio/packages.py``. The hermetic twin is
``tests/unit/test_studio_share_check.py``.

The world is the one of ``test_studio_package_audience_r8.py``: two orgs on a
phase-4 promoted scratch database, and the real handlers as the app role. Run it
as that file says. Without the database every test here SKIPS, and a skip is
not a pass.

**The cases** are the ones of the row: 2 to 9 and 12 to 15.

**The mutations.** Each ran on 2026-12-24, and the test in brackets went red.

* ``_MEMBERS_SQL`` with no org, or with each status (case 3).
* An entry with no word matches each person, or a part of a word matches (case 2).
* The share skips the hash (cases 5 and 6), or the version (case 4).
* The hash holds the addresses only (cases 5 and 6).
* No ``_acting_agent`` in the check, the share or the unshare (case 9).
* The check takes the lock (``test_r8_the_check_takes_no_lock_and_writes_nothing``).
* ``kept`` counts the share, or the audience reads the first page (case 12).
* No refusal of another owner, of an app that is not kept, or of code with no
  approval (case 7).
* The unshare knows each member, or a stranger costs one more query (case 3).
* One guest role of two makes a guest (the guest case), or a guest with no
  active account shows (case 12).
* The log names the people (case 15).
* A null key counts as no key, or the share builds its card with no lock (the
  hermetic twin).
"""

from __future__ import annotations

import asyncio
import json
import random
import uuid
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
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
from gateway.package_host import resolve, share_check, store, viewer
from gateway.routes.crm.access import my_groups
from gateway.routes.studio import packages
from sqlalchemy import text

from tests.unit import test_studio_package_audience_r8 as aud
from tests.unit._tenant_ladder import triggers_off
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
    _install,
    _run,
    app_engine,
    promoted,
    world,
)

pytestmark = _DB_GATE

ANA_LOW = ANA.lower()
PUBLISHER = ("feature:studio", "studio:publish")
UNKNOWN = f"nobody.{TAG}@s3a1.test"


async def _call(w: Any, route: str, payload: Any = None, *, org: str = "", email: str = OWEN,
                grants: tuple[str, ...] = PUBLISHER, person: str | None = None,
                **who: Any) -> tuple[int, Any]:
    org = org or w.a
    user = UserContext(**{"email": email, "role": UserRole.EMPLOYEE,
                          "access": build_access(list(grants)), "organization_id": org, **who})
    kwargs: dict[str, Any] = {"package_id": w.pid, "user": user}
    if person is None:
        kwargs["request"] = aud._Request(payload)
    else:
        kwargs["email"] = person
    token = bind_tenant(org)
    try:
        return 200, await getattr(packages, route)(**kwargs)
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _check(w: Any, *people: Any, act: str = "share", **kw: Any) -> tuple[int, Any]:
    return await _call(w, "check_share", {"people": list(people), "act": act}, **kw)


async def _send(w: Any, card: dict[str, Any], **kw: Any) -> tuple[int, Any]:
    """The share as the next slice sends it: from the card alone."""
    return await _call(w, "share_package", {
        "people": [p["email"] for p in card["people"]],
        "version": card["version"], "share_hash": card["share_hash"]}, **kw)


async def _unshare(w: Any, person: str, **kw: Any) -> tuple[int, Any]:
    return await _call(w, "unshare_package", person=person, **kw)


def _ok(got: tuple[int, Any]) -> Any:
    assert got[0] == 200, got
    return got[1]


def _rows(w: Any, sql: str) -> list[Any]:
    with w.p.admin_engine.connect() as c:
        return [r[0] for r in c.execute(text(sql), {"p": w.pid}).all()]


def _grants(w: Any) -> list[str]:
    return _rows(w, "SELECT subject FROM app_grants WHERE app_id = CAST(:p AS uuid) ORDER BY 1")


def _audits(w: Any) -> list[Any]:
    return _rows(w, "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
                    "AND detail->>'op' LIKE 'package.%share' ORDER BY id")


def _status(w: Any, email: str, status: str) -> None:
    _admin(w, "UPDATE app_user SET status = :s WHERE email = :e", s=status, e=email)


# ── The card, and the share that follows it ────────────────────────────────


def test_r8_the_owner_checks_shares_and_the_person_opens(world) -> None:  # noqa: F811
    async def go() -> tuple[Any, Any, Any, Any]:
        card = _ok(await _check(world, "ana", CAT.upper(), GUS))
        before = await aud._open(world, ANA)
        return card, before, await _send(world, card), await aud._open(world, ANA)

    card, before, sent, after = _run(world, go)
    json.dumps(card)
    assert {k: v for k, v in card.items() if k not in ("share_hash", "asked")} == {
        "package_id": world.pid, "act": "share", "app_name": "Site visits", "version": 1,
        "installed_version": 1, "kept": True, "ends_at": None, "paused": False,
        "reads_apps": False, "people": [
            {"email": e, "name": n, "has_studio": s, "guest": False, "roles": [],
             "can_save": False, "can_delete": False, "core": False, "shared": False, "opens": None,
             "gets": {"through": "share", "team": None, "version": 1}}
            for e, n, s in ((ANA_LOW, "Ana Diaz", True), (CAT, "Cat Moss", True),
                            (GUS, "Gus Guest", False))
        ]}
    assert card["asked"][0] == {"position": 1, "result": "one", "people": [card["people"][0]],
                                "people_more": 0, "message": None}
    assert before[0] == 404 and after == (200, 1)
    assert sent == (200, {"people": [ANA_LOW, CAT, GUS]})
    assert _grants(world) == sorted([ANA_LOW, CAT, GUS])


def _make_guests(w: Any, *emails: str) -> None:
    _admin(w, "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) VALUES "
              "(CAST(:o AS uuid), 'guest', 'Guest', true, 40) ON CONFLICT DO NOTHING", o=w.a)
    for email in emails:
        _admin(w, "INSERT INTO user_role (user_id, role_id, organization_id) SELECT u.id, r.id, "
                  "u.organization_id FROM app_user u JOIN org_role r ON r.slug = 'guest' "
                  "AND r.organization_id = u.organization_id WHERE u.email = :e", e=email)


def test_r8_a_guest_says_so_and_two_roles_make_no_guest(world) -> None:  # noqa: F811
    _make_guests(world, GUS, ANA)
    card = _ok(_run(world, lambda: _check(world, GUS, ANA)))
    assert [(p["guest"], p["has_studio"]) for p in card["people"]] == [(True, False), (False, True)]


def test_r8_case_2_one_name_with_two_people_gives_no_hash(world) -> None:  # noqa: F811
    _admin(world, "UPDATE app_user SET display_name = 'Ana Moss' WHERE email = :e", e=CAT)

    async def go() -> list[Any]:
        return [_ok(await _check(world, *asked))
                for asked in (("ANA",), ("Ána Moss",), ("ana", BEN), ("an",), ("%",), ("_",),
                              ("a%",), ("' OR 1=1 --",))]

    two, exact, mixed, *nothing = _run(world, go)
    [row] = two["asked"]
    assert row["result"] == "many" and two["share_hash"] is None and two["people"] == []
    assert [p["email"] for p in row["people"]] == [ANA_LOW, CAT]
    assert [p["name"] for p in row["people"]] == ["Ana Diaz", "Ana Moss"]
    assert [p["email"] for p in exact["people"]] == [CAT] and exact["share_hash"]
    assert mixed["share_hash"] is None and mixed["people"] == []
    for got in nothing:
        assert got["asked"] == nothing[0]["asked"] and got["asked"][0]["result"] == "none"
    assert _grants(world) == []


def test_r8_a_name_with_many_people_is_cut_and_counted(world) -> None:  # noqa: F811
    _admin(world, "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                  "SELECT 'x' || n || :t, 'Xavier ' || n, 'employee', 'active', :o "
                  "FROM generate_series(1, 3000) n", t=f".{TAG}@s3a1.test", o=world.a)

    async def go() -> tuple[Any, float]:
        loop = asyncio.get_running_loop()
        start = loop.time()
        got = _ok(await _check(world, *["xavier"] * 10))
        return got, loop.time() - start

    got, spent = _run(world, go)
    assert [len(a["people"]) for a in got["asked"]] == [share_check.MAX_MATCHES] * 10
    assert got["asked"][0]["people_more"] == 3000 - share_check.MAX_MATCHES
    assert spent < 5, spent


def _none_of(w: Any, act: str, asked: tuple[str, ...]) -> tuple[list[bytes], list[list[str]]]:
    """The bytes of the answer for each of *asked*, and the statements it ran."""
    texts: list[list[str]] = []

    async def go() -> list[bytes]:
        out = []
        for one in asked:
            seen: list[str] = []
            real = packages._tenant_session

            @asynccontextmanager
            async def session(real: Any = real, seen: list[str] = seen) -> Any:
                async with real() as db:
                    run = db.execute

                    async def execute(sql: Any, *a: Any, **k: Any) -> Any:
                        seen.append(str(sql))
                        return await run(sql, *a, **k)

                    db.execute = execute
                    yield db

            packages._tenant_session = session
            try:
                out.append(json.dumps(await _check(w, one, act=act)).encode())
            finally:
                packages._tenant_session = real
            texts.append(seen)
        return out

    return _run(w, go), texts


@pytest.mark.parametrize("bypass", [False, True])
def test_r8_case_3_nobody_has_one_answer(world, bypass: bool) -> None:  # noqa: F811
    """With *bypass*, the engine is the superuser, so only the org in each
    statement keeps org B out."""
    _status(world, SUE, "suspended")
    _status(world, ROB, "removed")
    _status(world, DEB, "invited")
    if bypass:
        world.p = SimpleNamespace(admin_engine=world.p.admin_engine,
                                  app_url=world.p.admin_engine.url)
    who = (UNKNOWN, ZED, SUE, ROB, DEB)
    bodies, ran = _none_of(world, "share", who)
    assert len(set(bodies)) == 1, bodies
    assert all(one == ran[0] for one in ran) and len(ran[0]) > 3
    names, _ = _none_of(world, "share", ("Nobody Here", "Zed Other", "Sue Spender", "Rob Gone"))
    assert set(names) == set(bodies)
    status, got = json.loads(bodies[0])
    assert status == 200 and got["share_hash"] is None and got["people"] == []
    assert got["asked"] == [{"position": 1, "result": "none", "people": [], "people_more": 0,
                             "message": share_check.NO_MEMBER}]
    # An unshare says the same of a member with no share.
    gone, ran = _none_of(world, "unshare", (*who, ANA, CAT))
    assert len(set(gone)) == 1 and all(one == ran[0] for one in ran)
    assert json.loads(gone[0])[1]["asked"][0]["message"] == share_check.NO_SHARE


def test_r8_org_b_never_reads_the_app_of_org_a(world) -> None:  # noqa: F811
    """As the superuser, so only the org in the statement refuses."""
    world.p = SimpleNamespace(admin_engine=world.p.admin_engine, app_url=world.p.admin_engine.url)
    assert _run(world, lambda: _check(world, ZED, org=world.b)) == (404, "Not found")


# ── What moves between the card and the share ──────────────────────────────


def _between(w: Any, act: Callable[[], Awaitable[None]], *people: str) -> tuple[int, Any]:
    async def go() -> tuple[int, Any]:
        card = _ok(await _check(w, *people))
        assert card["share_hash"], card
        await act()
        return await _send(w, card)

    return _run(w, go)


def test_r8_case_4_a_publish_between_writes_nothing(world) -> None:  # noqa: F811
    status, got = _between(world, lambda: aud._publish(world), ANA)
    assert status == 409 and got["code"] == "version_changed" and got["live_version"] == 2
    assert _grants(world) == [] and _audits(world) == []


async def _waits(w: Any) -> None:
    """Return when one session of this database waits for a lock."""
    for _ in range(200):
        async with tenant_session(w.a) as db:
            if (await db.execute(text(
                "SELECT count(*) FROM pg_locks WHERE NOT granted AND pid IN (SELECT pid FROM "
                "pg_stat_activity WHERE datname = current_database())"))).scalar():
                return
        await asyncio.sleep(0.05)
    raise AssertionError("no session waited")


def test_r8_case_4_a_share_that_waits_for_a_publish_sees_it(
    world, monkeypatch,  # noqa: F811
) -> None:
    """A real race. The publish of the route holds the row, moved the version
    and has not committed. The share waits for it, and then reads version 2."""
    real, sent = packages._keep_install, []

    async def go() -> tuple[int, Any]:
        card = _ok(await _check(world, ANA))

        async def keep(*args: Any) -> None:
            await real(*args)
            sent.append(asyncio.create_task(_send(world, card)))
            await _waits(world)
            assert not sent[0].done()

        monkeypatch.setattr(packages, "_keep_install", keep)
        await aud._publish(world)
        return await asyncio.wait_for(sent[0], 20)

    status, got = _run(world, go)
    assert status == 409 and got["code"] == "version_changed" and got["live_version"] == 2
    assert _grants(world) == [] and _audits(world) == []


def test_r8_case_4_a_publish_that_waits_for_a_share_comes_after_it(
    world, monkeypatch,  # noqa: F811
) -> None:
    """The other order. The share built its card under the locks, so the publish
    waits, and the share writes at the version of the card."""
    real, sent = share_check.card, []

    async def go() -> tuple[int, Any]:
        card = _ok(await _check(world, ANA))

        async def held(db: Any, **kw: Any) -> Any:
            out = await real(db, **kw)
            sent.append(asyncio.create_task(aud._publish(world)))
            await _waits(world)
            assert not sent[0].done()
            return out

        monkeypatch.setattr(share_check, "card", held)
        got = await _send(world, card)
        await asyncio.wait_for(sent[0], 20)
        return got

    assert _run(world, go) == (200, {"people": [ANA_LOW]})
    [row] = _rows(world, "SELECT app_version FROM app_audit WHERE app_id = CAST(:p AS uuid) "
                         "AND detail->>'op' = 'package.share'")
    assert row == 1 and _grants(world) == [ANA_LOW]


@pytest.mark.parametrize(("sql", "code"), [
    ("UPDATE app_user SET status = 'suspended' WHERE email = :e", "consent_changed"),
    ("UPDATE app_user SET status = 'removed' WHERE email = :e", "consent_changed"),
    ("DELETE FROM app_user WHERE email = :e", "consent_changed"),
    ("UPDATE app_user SET display_name = 'Eve' WHERE email = :e", "consent_changed"),
    ("DELETE FROM user_role WHERE user_id = (SELECT id FROM app_user WHERE email = :e)",
     "consent_changed"),
    ("UPDATE apps SET paused_at = now() WHERE id = CAST(:p AS uuid) AND :e <> ''",
     "consent_changed"),
    ("UPDATE package_install SET ends_at = now() + interval '9 days' "
     "WHERE app_id = CAST(:p AS uuid) AND :e <> ''", "not_kept"),
    ("UPDATE package_install SET state = 'paused' WHERE app_id = CAST(:p AS uuid) AND :e <> ''",
     "not_active"),
])
def test_r8_cases_5_and_6_one_change_refuses_the_whole_share(
    world, sql: str, code: str,  # noqa: F811
) -> None:
    async def move() -> None:
        _admin(world, sql, e=CAT)

    status, got = _between(world, move, ANA, BEN, CAT)
    assert status == 409 and got["code"] == code, got
    assert _grants(world) == [] and _audits(world) == []


def test_r8_a_hash_serves_one_act_and_one_list(world) -> None:  # noqa: F811
    async def go() -> list[tuple[int, Any]]:
        _ok(await _call(world, "share_package", {"people": [ANA]}))
        undo = _ok(await _check(world, ANA, act="unshare"))
        one = _ok(await _check(world, ANA))
        assert undo["share_hash"] and undo["share_hash"] != one["share_hash"]
        more = {**one, "people": [*one["people"], {"email": BEN}]}
        return [await _send(world, undo), await _send(world, more), await _send(world, one)]

    undo, more, one = _run(world, go)
    assert undo[0] == more[0] == 409 and one == (200, {"people": [ANA_LOW]})
    assert _grants(world) == [ANA_LOW]


# ── The refusals of the share ──────────────────────────────────────────────


def _both(w: Any, *people: str) -> tuple[int, Any]:
    """The check refuses as the share does."""
    got = _run(w, lambda: _check(w, *people))
    assert got == _run(w, lambda: _call(w, "share_package", {"people": list(people)}))
    return got


def test_r8_case_7_not_kept_unapproved_code_and_another_owner(world) -> None:  # noqa: F811
    _admin(world, "INSERT INTO app_grants (organization_id, app_id, subject, role, granted_by) "
                  "VALUES (:o, CAST(:p AS uuid), :s, 'use', :b)", o=world.a, s=CAT, b=BEN)
    status, got = _both(world, ANA, CAT)
    assert status == 409 and got["code"] == "shared_by_another_owner" and "@" not in str(got)
    _admin(world, "UPDATE package_install SET ends_at = now() + interval '9 days' "
                  "WHERE app_id = CAST(:p AS uuid)")
    assert _both(world, ANA)[1]["code"] == "not_kept"
    # A stored version is fixed, so go past its trigger.
    with world.p.admin_engine.begin() as c, triggers_off(c, "app_versions"):
        c.execute(text("UPDATE app_versions SET files = '{\"main.py\": \"x\"}', "
                       "files_sha256 = repeat('a', 64) WHERE app_id = CAST(:p AS uuid)"), {"p": world.pid})
    status, got = _both(world, ANA)
    assert status == 409 and got["code"] == "approval_required"
    assert _grants(world) == [CAT] and _audits(world) == []


def test_r8_case_8_only_the_owner_with_the_right(world) -> None:  # noqa: F811
    async def go() -> dict[str, list[tuple[int, Any]]]:
        _ok(await _call(world, "share_package", {"people": [ANA]}))
        out: dict[str, list[tuple[int, Any]]] = {}
        for name, kw in (("no right", {"grants": aud.STUDIO}), ("viewer", {"email": ANA}),
                         ("other owner", {"email": BEN}), ("org B", {"email": ZED, "org": world.b}),
                         ("org B as Owen", {"org": world.b})):
            out[name] = [await _check(world, CAT, **kw),
                         await _check(world, CAT, act="unshare", **kw),
                         await _call(world, "share_package", {"people": [CAT]}, **kw),
                         await _unshare(world, ANA if kw.get("email") != ANA else CAT, **kw)]
        return out

    got = _run(world, go)
    assert [s for s, _ in got.pop("no right")] == [403] * 4
    for name, answers in got.items():
        assert answers == [(404, "Not found")] * 4, name
    assert _grants(world) == [ANA_LOW]


def test_r8_case_9_an_agent_a_run_and_a_sandbox_get_404(world) -> None:  # noqa: F811
    async def go() -> list[tuple[int, Any]]:
        _ok(await _call(world, "share_package", {"people": [ANA]}))
        out = []
        for who in ({"agent": AgentScope(connection_id=str(uuid.uuid4()))},
                    {"run_agent": "agent-x"},
                    {"sandbox": SandboxScope(run_id="r", thread_id="t", phase="run")}):
            out += [await _check(world, CAT, **who),
                    await _call(world, "share_package", {"people": [CAT]}, **who),
                    await _unshare(world, ANA, **who)]
        return out

    assert _run(world, go) == [(404, "Not found")] * 9
    assert _grants(world) == [ANA_LOW]


# ── The unshare ────────────────────────────────────────────────────────────


def _keeps(w: Any, *people: str) -> dict[str, Any]:
    got = _ok(_run(w, lambda: _check(w, *people, act="unshare")))
    return {p["email"]: p["keeps"] for p in got["people"]}


def test_r8_case_12_an_unshare_says_who_keeps_the_app(world) -> None:  # noqa: F811
    async def go() -> None:
        _ok(await _call(world, "share_package", {"people": [ANA, BEN, CAT, SUE]}))
        await _install(world, CAT)  # a repair pin of Cat
        await _install(world, SALES)
        await aud._publish(world)

    _run(world, go)
    team = {"through": "group", "team": "Sales", "version": 1}
    copy = {"through": "other", "team": None, "version": 1}
    _admin(world, "DELETE FROM user_role WHERE user_id = "
                  "(SELECT id FROM app_user WHERE email = :e)", e=SUE)
    _make_guests(world, SUE)
    _status(world, SUE, "suspended")
    assert _keeps(world, "ana", "ben ito", CAT, SUE) == {
        ANA_LOW: None, BEN: team, CAT: copy, SUE: None}
    # A suspended person has no name here, and a name never finds that person.
    by_name = _ok(_run(world, lambda: _check(world, "Sue Spender", act="unshare")))
    assert by_name["asked"][0]["result"] == "none"
    by_mail = _ok(_run(world, lambda: _check(world, SUE, act="unshare")))
    [sue] = _rows(world, "SELECT CAST(id AS text) FROM app_user WHERE CAST(:p AS text) <> '' "
                         f"AND email = '{SUE}'")
    assert by_mail["people"] == [
        {"email": SUE, "user_id": sue, "active": False, "named_role": False, "name": None, "has_studio": False, "guest": False,
         "roles": [], "can_save": False, "can_delete": False, "core": False, "keeps": None, "roles_lost": [], "roles_back": []}]
    # The words are true: after the unshare, each person has what the card said.
    for person in (ANA, BEN, CAT, SUE):
        assert _run(world, lambda p=person: _unshare(world, p)) == (200, {"removed": True})
    assert [_run(world, lambda p=p: aud._open(world, p)) for p in (ANA, BEN, CAT)] == [
        (404, None), (200, 1), (200, 1)]
    _run(world, lambda: _call(world, "share_package", {"people": [ANA]}))
    _run(world, lambda: _install(world, "org", 2))
    assert _keeps(world, ANA) == {ANA_LOW: {"through": "org", "team": None, "version": 2}}
    _admin(world, "UPDATE apps SET paused_at = now() WHERE id = CAST(:p AS uuid)")
    got = _ok(_run(world, lambda: _check(world, ANA, act="unshare")))
    assert got["paused"] is True and got["people"][0]["keeps"] is None


def test_r8_case_12_a_person_past_the_first_page(world) -> None:  # noqa: F811
    tail = f".{TAG}@s3a1.test"
    _admin(world, "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                  "SELECT 'p' || lpad(n::text, 3, '0') || :t, 'Person ' || n, 'employee', "
                  "'active', :o FROM generate_series(1, 120) n", t=tail, o=world.a)
    _admin(world, "INSERT INTO app_grants (organization_id, app_id, subject, role, granted_by) "
                  "SELECT :o, CAST(:p AS uuid), 'p' || lpad(n::text, 3, '0') || :t, 'use', :b "
                  "FROM generate_series(1, 120) n", t=tail, o=world.a, b=OWEN)
    # Two teams reach the last person. The older install wins, and the card names it.
    _admin(world, "INSERT INTO org_group (organization_id, slug, display_name) "
                  "VALUES (:o, :s, 'Zebra')", o=world.a, s=f"zebra{TAG}")
    _admin(world, "INSERT INTO org_group_member (group_id, user_id, organization_id) SELECT g.id, "
                  "u.id, g.organization_id FROM org_group g, app_user u WHERE g.organization_id = "
                  ":o AND g.slug LIKE :s AND u.email = :e",
           o=world.a, s=f"%{TAG}", e=f"p120{tail}")
    _run(world, lambda: _install(world, f"group:zebra{TAG}"))
    _run(world, lambda: _install(world, SALES))
    # Each team is the older one in turn, so no fixed order of the rows is right.
    for older, name in ((f"group:zebra{TAG}", "Zebra"), (SALES, "Sales")):
        _admin(world, "UPDATE package_install SET created_at = (SELECT min(created_at) FROM "
                      "package_install) - interval '1 day' WHERE app_id = CAST(:p AS uuid) "
                      "AND scope_subject = :s", s=older)
        assert _keeps(world, "person 119", "Person 120") == {
            f"p119{tail}": None, f"p120{tail}": {"through": "group", "team": name, "version": 1}}
        # A person with no share: the share card names the same team.
        _admin(world, "DELETE FROM app_grants WHERE subject = :s", s=f"p120{tail}")
        [got] = _ok(_run(world, lambda: _check(world, "Person 120")))["people"]
        assert got["shared"] is False and got["opens"]["team"] == name
        assert _run(world, lambda: _call(
            world, "share_package", {"people": [f"p120{tail}"]}))[0] == 200


def test_r8_cases_13_and_14_an_unshare_ends_the_role(world) -> None:  # noqa: F811
    async def go() -> list[tuple[int, Any]]:
        out = [await _call(world, "share_package", {"people": [ANA]})]
        _admin(world, "UPDATE package_install SET role_map = CAST(:m AS jsonb) "
                      "WHERE app_id = CAST(:p AS uuid)", m=json.dumps({"editor": [ANA_LOW]}))
        out += [await _unshare(world, ANA), await _unshare(world, ANA)]
        card = _ok(await _check(world, ANA))
        return [*out, await _send(world, card)]

    got = _run(world, go)
    assert got[1:3] == [(200, {"removed": True}), (200, {"removed": False})]
    assert got[3] == (200, {"people": [ANA_LOW]})
    [roles] = _rows(world, "SELECT role_map FROM package_install WHERE app_id = CAST(:p AS uuid)")
    assert ANA_LOW not in json.dumps(roles)


def test_r8_an_unshare_by_the_id_puts_no_address_in_the_path(world) -> None:  # noqa: F811
    """The id of the check works, also for a suspended person. Each other id of a member of
    the org, of org B or of nobody gives one answer, and the id of the owner is refused."""
    def ident(email: str) -> str:
        return _rows(world, "SELECT CAST(id AS text) FROM app_user WHERE CAST(:p AS text) <> '' "
                            f"AND email = '{email}'")[0]

    async def go() -> list[Any]:
        _ok(await _call(world, "share_package", {"people": [ANA, SUE]}))
        _status(world, SUE, "suspended")
        card = _ok(await _check(world, ANA, SUE, act="unshare"))
        assert [p["user_id"] for p in card["people"]] == [ident(ANA), ident(SUE)]
        nobody = [await _unshare(world, i) for i in (ident(CAT), ident(ZED), str(uuid.uuid4()))]
        assert _grants(world) == [ANA_LOW, SUE]
        own = await _unshare(world, ident(OWEN))
        other = await _unshare(world, ident(ANA), email=ZED, org=world.b)
        return [nobody, own, other, [await _unshare(world, p["user_id"]) for p in card["people"]]]

    nobody, own, other, gone = _run(world, go)
    assert nobody == [(200, {"removed": False})] * 3
    # An id that took nothing leaves no address in the audit row.
    rows = [a for a in _audits(world) if a["op"] == "package.unshare"]
    assert [(a["removed"], a.get("person")) for a in rows] == [
        (False, None), (True, ANA_LOW), (True, SUE)] and CAT not in json.dumps(rows)
    assert own[0] == 422 and own[1]["code"] == "own_address" and other == (404, "Not found")
    assert gone == [(200, {"removed": True})] * 2 and _grants(world) == []


# ── An archived install, and each mix of installs ──────────────────────────


def test_r8_an_archived_install_never_hides_what_a_person_keeps(world) -> None:  # noqa: F811
    """F1. The expiry job archives the private install, and Ana still opens the
    app through the org install. A share is refused, and an unshare works."""

    async def go() -> Any:
        _ok(await _call(world, "share_package", {"people": [ANA]}))
        await _install(world, "org")
        async with tenant_session(world.a) as db:
            iid = await store.private_install_id(db, app_id=world.pid, member=OWEN)
            await db.execute(text("UPDATE package_install SET ends_at = now() - interval '1 day' "
                                  "WHERE id = CAST(:i AS uuid)"), {"i": iid})
            await store.expire_due(db, now=datetime.now(UTC))
        assert await aud._open(world, ANA) == (200, 1)
        got = _ok(await _check(world, ANA, act="unshare"))
        assert await _unshare(world, ANA) == (200, {"removed": True})
        return got, await aud._open(world, ANA)

    got, after = _run(world, go)
    assert got["people"][0]["keeps"] == {"through": "org", "team": None, "version": 1}
    assert after == (200, 1)
    assert _rows(world, "SELECT state FROM package_install WHERE app_id = CAST(:p AS uuid) "
                        "AND scope_kind = 'private'") == ["archived"]
    status, got = _both(world, ANA)
    assert status == 409 and got["code"] == "not_active" and _grants(world) == []


def _shuffle(w: Any, rng: random.Random, ids: dict[str, str]) -> tuple[str, bool]:
    """Random installs of the app, and a share with each of the three. Gives the
    state of the private install of Owen, and if it has an end date."""
    own = ("", False)
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE apps SET paused_at = CASE WHEN :b THEN now() END "
                       "WHERE id = CAST(:p AS uuid)"), {"p": w.pid, "b": rng.random() < 0.1})
        for scope, iid in ids.items():
            # An install that is off stands for one that is not there.
            state = rng.choice(["active", "active", "active", "paused", "archived"])
            days = rng.choice([None, None, -3, 9])
            c.execute(text(
                "UPDATE package_install SET state = :s, version = :v, "
                "archived_at = CASE WHEN :s = 'archived' THEN now() END, "
                "ends_at = CASE WHEN CAST(:d AS int) IS NULL THEN NULL "
                "ELSE now() + make_interval(days => CAST(:d AS int)) END, "
                "created_at = now() - make_interval(days => :o) WHERE id = CAST(:i AS uuid)"),
                {"s": state, "v": rng.randint(1, 3), "d": days, "o": rng.randint(1, 9), "i": iid})
            if scope == OWEN:
                own = (state, days is not None)
        c.execute(text("DELETE FROM app_grants WHERE app_id = CAST(:p AS uuid)"), {"p": w.pid})
        for person in (ANA_LOW, BEN, CAT):
            c.execute(text(
                "INSERT INTO app_grants (organization_id, app_id, subject, role, granted_by) "
                "VALUES (:o, CAST(:p AS uuid), :s, 'use', :b)"),
                {"o": w.a, "p": w.pid, "s": person, "b": OWEN})
    return own


def test_r8_each_mix_of_installs_agrees_with_the_open_route(world) -> None:  # noqa: F811
    """The card against what the person really opens, before and after the act."""
    rng, people = random.Random(6701), (ANA_LOW, BEN, CAT)
    seen: set[tuple[str, bool]] = set()

    async def opens() -> list[int | None]:
        return [(await aud._open(world, p))[1] for p in people]

    def versions(got: Any, key: str) -> list[int | None]:
        return [p[key] and p[key]["version"] for p in got["people"]]

    async def go() -> None:
        await aud._publish(world)
        await aud._publish(world)
        ids = {s: await _install(world, s) for s in ("org", SALES, BEN, CAT)}
        async with tenant_session(world.a) as db:
            ids[OWEN] = str(await store.private_install_id(db, app_id=world.pid, member=OWEN))
        for turn in range(60):
            state, ends = _shuffle(world, rng, ids)
            status, got = await _check(world, *people)
            if state == "active" and not ends:
                real = await opens()
                for p, v in zip(_ok((status, got))["people"], real, strict=True):
                    # A way that the owner did not give has no version (``other``).
                    other = p["opens"] is not None and p["opens"]["through"] == "other"
                    want = None if v is None or other else v
                    assert (p["opens"] is None) is (v is None), turn
                    assert p["opens"] is None or p["opens"]["version"] == want, turn
                assert all(p["shared"] for p in got["people"])
            else:
                assert status == 409 and got["code"] == (
                    "not_kept" if state == "active" else "not_active"), turn
            card = _ok(await _check(world, *people, act="unshare"))
            for person in people:
                assert (await _unshare(world, person))[1] == {"removed": True}
            assert versions(card, "keeps") == await opens(), (turn, state)
            seen.update((state, v is not None) for v in versions(card, "keeps"))

    _run(world, go)
    assert seen == {(s, k) for s in ("active", "paused", "archived") for k in (True, False)}


# ── The role that an act gives or takes, and who has the app already ───────


def _map(w: Any, scope: str, roles: dict[str, list[str]] | None) -> None:
    _admin(w, "UPDATE package_install SET role_map = CAST(:m AS jsonb) WHERE app_id = "
              "CAST(:p AS uuid) AND scope_subject = :s", m=json.dumps(roles or {}), s=scope)


def _writable(w: Any) -> None:
    """Version 2 of the app has an action that creates a record."""
    [doc] = _rows(w, "SELECT manifest FROM app_versions WHERE app_id = CAST(:p AS uuid)")
    doc = dict(doc, actions=[*doc["actions"], {"id": "add", "uses": "object:visit.create"}])
    assert _run(w, lambda: aud._call("save_draft", w.a, OWEN, w.pid, doc))[0] == 200
    _run(w, lambda: aud._publish(w))


@pytest.mark.parametrize("subject", ["org", f"group:else{TAG}", BEN],
                         ids=["everybody", "a group", "the person"])
def test_r8_a_share_says_the_role_that_the_person_gets(
    world, monkeypatch, subject: str,  # noqa: F811
) -> None:
    """The map of the private install can name everybody, a group with no install,
    or the person. The door then lets the person save."""
    _admin(world, "INSERT INTO org_group (organization_id, slug, display_name) "
                  "VALUES (:o, :s, 'Else')", o=world.a, s=f"else{TAG}")
    _admin(world, "INSERT INTO org_group_member (group_id, user_id, organization_id) "
                  "SELECT g.id, u.id, g.organization_id FROM org_group g, app_user u WHERE "
                  "g.organization_id = :o AND g.slug = :s AND u.email = :e",
           o=world.a, s=f"else{TAG}", e=BEN)
    _writable(world)
    _map(world, OWEN, {EDITOR: [subject]})

    def one(act: str = "share") -> tuple[Any, Any, Any]:
        [p] = _ok(_run(world, lambda: _check(world, BEN, act=act)))["people"]
        return p["roles"], p["can_save"], p.get("roles_lost")

    assert one() == ([], False, None), "the flag is off"
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", world.a)
    assert one() == ([EDITOR], True, None)
    # A role that the version does not declare gives nothing, as at the door.
    _map(world, OWEN, {"ghost": [subject]})
    assert one() == ([], False, None)
    _map(world, OWEN, {EDITOR: [subject]})
    card = _ok(_run(world, lambda: _check(world, BEN)))
    assert _run(world, lambda: _send(world, card))[0] == 200

    async def at_the_door() -> Any:
        async with tenant_session(world.a) as db:
            app = viewer.installed(await resolve.visible_installs(db, viewer=BEN), world.pid)
        return sorted(viewer.row_viewer(BEN, app, world.a).roles)

    assert _run(world, at_the_door) == [EDITOR]

    async def groups() -> Any:
        async with tenant_session(world.a) as db:
            many = await store.read_groups_of(db, [BEN, ANA_LOW, CAT, ZED])
            return many, {e: g for e in (BEN, ANA_LOW, CAT, ZED) if (g := await my_groups(db, e))}

    # The card reads the groups as the open route does.
    many, single = _run(world, groups)
    assert many == single and f"group:else{TAG}" in many[BEN]
    assert one("unshare") == ([], False, [EDITOR])
    # Only a role of everyone or of a team comes back with a new share.
    [back] = _ok(_run(world, lambda: _check(world, BEN, act="unshare")))["people"]
    assert back["roles_back"] == ([] if subject == BEN else [EDITOR]) and back["active"] is True
    # Through the team, the person keeps the role of the map of the team.
    _run(world, lambda: _install(world, SALES, 2))
    assert one("unshare") == ([], False, [])
    _map(world, SALES, {EDITOR: [SALES]})
    assert one("unshare") == ([EDITOR], True, [])


def test_r8_a_share_can_win_over_the_copy_of_the_person(
    world, monkeypatch,  # noqa: F811
) -> None:
    """The older private install wins. So a share changes the install of a person
    with a newer copy, and the role is the role of the install that wins."""
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", world.a)
    _writable(world)
    _run(world, lambda: _install(world, CAT, 2))
    _map(world, OWEN, {EDITOR: ["org"]})
    for days, roles in ((-9, [EDITOR]), (9, [])):
        _admin(world, "UPDATE package_install SET created_at = now() + make_interval("
                      "days => CAST(:d AS int)) WHERE app_id = CAST(:p AS uuid) "
                      "AND scope_subject = :s", d=days, s=OWEN)
        [got] = _ok(_run(world, lambda: _check(world, CAT)))["people"]
        assert got["opens"] == {"through": "other", "team": None, "version": None}
        assert got["gets"]["through"] == ("share" if roles else "other")
        assert got["gets"]["version"] == (2 if roles else None), "no version of another copy"
        assert got["roles"] == roles
        assert got["can_save"] is bool(roles)


def test_r8_a_paused_app_says_no_role_and_the_end_of_the_pause_moves_the_hash(
    world, monkeypatch,  # noqa: F811
) -> None:
    """The org install gives no role, and the private one gives ``+editor``. The
    org install wins after the pause, so a role of the private one is wrong."""
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", world.a)
    _run(world, lambda: _install(world, "org"))
    _map(world, OWEN, {EDITOR: ["org"]})
    pause = "UPDATE apps SET paused_at = {} WHERE id = CAST(:p AS uuid)"
    _admin(world, pause.format("now()"))
    card = _ok(_run(world, lambda: _check(world, ANA)))
    unknown = {"roles": None, "can_save": None, "can_delete": None, "core": None}
    assert card["paused"] is True and card["people"][0].items() >= {
        **unknown, "shared": False, "opens": None, "gets": None}.items()
    _run(world, lambda: _call(world, "share_package", {"people": [ANA]}))
    back = _ok(_run(world, lambda: _check(world, ANA, act="unshare")))
    assert back["people"][0].items() >= {**unknown, "roles_lost": None, "roles_back": None, "keeps": None}.items()
    _run(world, lambda: _unshare(world, ANA))
    _admin(world, pause.format("NULL"))
    status, got = _run(world, lambda: _send(world, card))
    assert status == 409 and got["code"] == "consent_changed" and _grants(world) == []
    [now] = _ok(_run(world, lambda: _check(world, ANA)))["people"]
    assert now["roles"] == [] and now["can_save"] is False and now["opens"]["through"] == "org"


def test_r8_the_named_read_takes_only_the_named_people(world) -> None:  # noqa: F811
    """The share runs it under the org lock. With no table statistics, no part of
    it may read each share or each member of a team of a big app."""
    aud._many(world, 1500, 20)
    people = [f"p{n}.{TAG}@s3a1.test" for n in range(1, 11)]

    async def go() -> Any:
        async with tenant_session(world.a) as db:
            ran: list[tuple[Any, Any]] = []
            run = db.execute

            async def execute(sql: Any, *a: Any) -> Any:
                ran.append((sql, a))
                return await run(sql, *a)

            db.execute = execute
            rows = await store.read_audience(db, app_id=world.pid, owner=OWEN, only=people)
            groups = await store.read_groups_of(db, people)
            _plan_setting, audience, members = ran
            return rows, groups, ["\n".join(r[0] for r in (await run(
                text(f"EXPLAIN (ANALYZE, TIMING OFF) {sql}"), *a)).all())
                for sql, a in (audience, members)]

    rows, groups, plans = _run(world, go)
    assert {e: len(g) for e, g in groups.items()} == dict.fromkeys(people, 20)
    assert {p.email for p in rows.people} == set(people)
    assert {len(p.teams) for p in rows.people} == {20}
    for plan in plans:
        assert "Nested Loop" not in plan and "JIT:" not in plan, plan
        [member] = [line for line in plan.splitlines() if "on org_group_member m" in line]
        read = int(member.rsplit("rows=", 1)[1].split()[0].split(".")[0])
        assert read == 200 and "loops=1)" in member, plan


def test_r8_the_statements_after_the_audience_read_have_the_normal_plan(
    world, monkeypatch,  # noqa: F811
) -> None:
    """The setting of the audience read stays for the transaction. A later
    statement with a nested loop then compiles for 0.1 s, under the org lock."""
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", world.a)
    _map(world, OWEN, {EDITOR: ["org"]})
    seen: list[str] = []
    real = viewer.core_app

    async def core_app(db: Any, app: Any, *more: Any) -> bool:
        seen.append((await db.execute(text("SHOW enable_nestloop"))).scalar_one())
        return await real(db, app, *more)

    async def groups(db: Any, emails: Any) -> Any:
        seen.append((await db.execute(text("SHOW enable_nestloop"))).scalar_one())
        return {}

    monkeypatch.setattr(viewer, "core_app", core_app)
    monkeypatch.setattr(share_check, "read_groups_of", groups)
    card = _ok(_run(world, lambda: _check(world, ANA)))
    assert _run(world, lambda: _send(world, card))[0] == 200
    assert seen == ["off", "on"] * 2


def test_r8_the_check_and_the_share_keep_the_settings_of_the_connection(
    world, monkeypatch,  # noqa: F811
) -> None:
    """A type lookup of asyncpg writes ``jit`` for the SESSION, and the pooled
    connection keeps it. So neither route may start one."""
    asyncpg = pytest.importorskip("asyncpg")
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", world.a)
    _map(world, OWEN, {EDITOR: ["org"]})
    lookups: list[Any] = []
    real = asyncpg.Connection._introspect_types

    async def spy(self: Any, typeoids: Any, timeout: Any) -> Any:
        lookups.append(typeoids)
        return await real(self, typeoids, timeout)

    async def state() -> list[Any]:
        async with tenant_session(world.a) as db:
            return [tuple(r) for r in (await db.execute(text(
                "SELECT name, setting FROM pg_settings WHERE name IN ('jit', 'enable_nestloop') "
                "ORDER BY name"))).all()]

    async def go() -> None:
        before = await state()
        assert [v for _n, v in before] == ["on", "on"]  # else the case proves nothing
        monkeypatch.setattr(asyncpg.Connection, "_introspect_types", spy)
        card = _ok(await _check(world, ANA, BEN))
        assert card["people"][0]["roles"] == [EDITOR]
        _ok(await _send(world, card))
        _ok(await _check(world, "ana", act="unshare"))
        assert await state() == before and lookups == []

    _run(world, go)


def test_r8_a_new_role_between_the_check_and_the_share_is_409(
    world, monkeypatch,  # noqa: F811
) -> None:
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", world.a)

    async def give() -> None:
        status, got = await _call(world, "set_install_roles", {
            "scope": "private", "role_map": {EDITOR: ["org"]}})
        assert status == 200, got

    status, got = _between(world, give, ANA)
    assert status == 409 and got["code"] == "consent_changed"
    assert _grants(world) == [] and _audits(world) == []


def test_r8_a_share_says_who_has_the_app_already(world) -> None:  # noqa: F811
    async def go() -> list[Any]:
        first = _ok(await _check(world, ANA, BEN))
        _ok(await _call(world, "share_package", {"people": [ANA]}))
        await _install(world, SALES)
        second = _ok(await _check(world, ANA, BEN))
        await _install(world, "org")
        return [first, second, _ok(await _check(world, ANA, BEN)),
                await _send(world, first)]

    first, second, third, late = _run(world, go)

    def has(got: Any) -> list[tuple[bool, str | None, str | None]]:
        return [(p["shared"], p["opens"] and p["opens"]["through"],
                 p["opens"] and p["opens"]["team"]) for p in got["people"]]

    assert has(first) == [(False, None, None)] * 2
    assert has(second) == [(True, "share", None), (False, "group", "Sales")]
    assert has(third) == [(True, "org", None), (False, "org", None)]
    # What each person gets after the share: with the org install in front, nothing changes.
    assert [[p["gets"]["through"] for p in got["people"]] for got in (first, third)] == [
        ["share", "share"], ["org", "org"]]
    assert late[0] == 409 and late[1]["code"] == "consent_changed"


def test_r8_the_hash_is_no_one_time_approval(world) -> None:  # noqa: F811
    """A known property, and the docstring of ``share_check`` says it."""

    async def go() -> list[int]:
        card = _ok(await _check(world, ANA))
        return [(await _send(world, card))[0], (await _unshare(world, ANA))[0],
                (await _send(world, card))[0]]

    assert _run(world, go) == [200, 200, 200]


# ── The check is a read, and nothing names a person ────────────────────────


def test_r8_the_check_takes_no_lock_and_writes_nothing(world, monkeypatch) -> None:  # noqa: F811
    """Another session holds the row of the app, the install and the org lock.
    The check still answers, in a transaction that refuses each write and each
    row lock."""
    real = packages._tenant_session

    @asynccontextmanager
    async def read_only() -> Any:
        async with real() as db:
            await db.execute(text("SET TRANSACTION READ ONLY"))
            await db.execute(text("SET LOCAL lock_timeout = '2s'"))
            yield db

    async def go() -> list[Any]:
        _ok(await _call(world, "share_package", {"people": [ANA]}))
        async with tenant_session(world.a) as db:
            await db.execute(text("SELECT 1 FROM apps WHERE id = CAST(:p AS uuid) FOR UPDATE"),
                             {"p": world.pid})
            iid = await store.private_install_id(db, app_id=world.pid, member=OWEN)
            assert iid is not None
            await store.locked_install(db, iid, "a test")
            monkeypatch.setattr(packages, "_tenant_session", read_only)
            return [await asyncio.wait_for(_check(world, ANA, "ben", act=act), 10)
                    for act in ("share", "unshare")]

    for got in _run(world, go):
        assert _ok(got)["asked"][0]["result"] == "one"
    assert len(_audits(world)) == 1  # the share alone


def test_r8_case_15_no_log_line_holds_a_person_and_nothing_is_sent(world) -> None:  # noqa: F811
    with world.p.admin_engine.connect() as c:
        boxes = [r[0] for r in c.execute(text(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND "
            "table_type = 'BASE TABLE' AND table_name ~ '(notif|push|outbox|email_send|mail_out)'"
        )).all()]
    assert boxes

    def counts() -> dict[str, int]:
        with world.p.admin_engine.connect() as c:
            return {t: c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() for t in boxes}

    async def go() -> None:
        card = _ok(await _check(world, "Ana", CAT))
        _ok(await _send(world, card))
        await _check(world, UNKNOWN, "Nobody Here")
        await _send(world, {**card, "share_hash": "0" * 64})
        _ok(await _check(world, ANA, act="unshare"))
        _ok(await _unshare(world, ANA))

    before = counts()
    with structlog.testing.capture_logs() as lines:
        _run(world, go)
    said = json.dumps(lines, default=str).lower()
    assert "studio.packages.shared" in said and "studio.packages.unshared" in said
    for word in ("@", "diaz", "moss", "nobody"):
        assert word not in said, word
    assert counts() == before
    shared, unshared = _audits(world)
    assert shared["people"] == [ANA_LOW, CAT] and unshared["person"] == ANA_LOW


def test_r8_no_error_of_the_store_repeats_an_address(world) -> None:  # noqa: F811
    async def go() -> list[tuple[int, Any]]:
        return [await _check(world, bad) for bad in
                (OWEN, "Owen Owner", f"a b.{TAG}@s3a1.test", f"group:{TAG}")]

    for status, got in _run(world, go):
        assert status == 422 and TAG not in json.dumps(got) and got["position"] == 1
