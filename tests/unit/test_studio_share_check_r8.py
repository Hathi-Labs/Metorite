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
import uuid
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import structlog
from acb_auth import AgentScope, UserContext, UserRole, build_access
from acb_auth.roles import SandboxScope
from acb_common.db import bind_tenant, release_tenant, tenant_session
from fastapi import HTTPException
from gateway.package_host import share_check, store
from gateway.routes.studio import packages
from sqlalchemy import text

from tests.unit import test_studio_package_audience_r8 as aud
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
        "people": [
            {"email": ANA_LOW, "name": "Ana Diaz", "has_studio": True, "guest": False},
            {"email": CAT, "name": "Cat Moss", "has_studio": True, "guest": False},
            {"email": GUS, "name": "Gus Guest", "has_studio": False, "guest": False},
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
    with world.p.admin_engine.begin() as c:  # a stored version is fixed, so go past its trigger
        c.execute(text("SET LOCAL session_replication_role = replica"))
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
    copy = {"through": "copy", "team": None, "version": 1}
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
    assert by_mail["people"] == [
        {"email": SUE, "name": None, "has_studio": False, "guest": False, "keeps": None}]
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
        assert status == 422 and TAG not in json.dumps(got)
