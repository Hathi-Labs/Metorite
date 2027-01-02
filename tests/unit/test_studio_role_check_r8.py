"""WS-STU SHARE-1c-3a: the check of a role change, on a real database (R8, task 6698).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-1c-3a.md``. Code:
``package_host/role_check.py``, ``store.checked_role_map`` and the route
``POST /studio/packages/{id}/install/roles/check``.

The real handlers run on a phase-4 promoted scratch database as the app role. The world
is the one of ``test_studio_package_audience_r8.py``. Each fact is compared with the real
``PUT`` of the same map, so no case copies a rule.

Without the database every test here SKIPS. A skip is not a pass::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private db>
    uv run pytest tests/unit/test_studio_role_check_r8.py -v -rs
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Callable
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import structlog
from acb_auth import AgentScope, UserRole
from acb_auth.roles import SandboxScope
from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_access import EDITOR
from gateway.package_host import role_check, role_facts, share_check, store
from gateway.routes.studio import packages
from sqlalchemy import text

from tests.unit import test_studio_install_roles_r8 as ir
from tests.unit import test_studio_package_audience_r8 as aud
from tests.unit import test_studio_package_viewer_r8 as vr
from tests.unit.test_studio_install_roles_r8 import (  # noqa: F401
    ANA_LOW,
    ENG,
    _audits,
    _get,
    _put,
    _stored,
    aworld,
)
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

UNKNOWN = f"nobody.{TAG}@s3a1.test"
#: The tables that a save of the roles, a share or an audit row changes.
TABLES = ("apps", "app_versions", "package_install", "app_grants", "app_audit", "app_user",
          "org_group", "org_group_member", "studio_objects")


def _manifest() -> dict[str, Any]:
    """``rep`` works on own visits and never sees the cost. ``lead`` reads the cost."""
    out = aud._manifest()
    out["roles"] = ["rep", "lead"]
    out["objects"] = [
        {"name": "visit", "fields": [
            {"key": "site", "type": "text"}, {"key": "who", "type": "person", "hot": True},
            {"key": "cost", "type": "number", "sensitivity": "personal"}],
         "access": [{"role": "rep", "read": {"where": "who = $me"}, "write": "all"},
                    {"role": "lead", "read": "all", "reveal": ["cost", "site"]}]},
        {"name": "note", "fields": [{"key": "text", "type": "text"}]}]
    out["actions"] = [{"id": f"{o}_{v}", "uses": f"object:{o}.{v}"}
                      for o in ("visit", "note") for v in ("list", "create", "delete")]
    return out


@pytest.fixture
def rworld(aworld, monkeypatch):  # noqa: F811
    """The world with an app that has two roles, published by Owen."""

    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", aworld.a)

    async def go() -> None:
        status, got = await aud._call("create_package", aworld.a, OWEN, payload=_manifest())
        assert status == 200, got
        aworld.pid = str(got["package"]["id"])
        await aud._publish(aworld)

    _run(aworld, go)
    return aworld


async def _call(w: Any, body: Any, *, pid: str = "", email: str = OWEN, org: str = "",
                grants: tuple[str, ...] = vr.PUBLISHER, **who: Any) -> tuple[int, Any]:
    """The check through the wiring of ``test_studio_install_roles_r8._route``."""
    if "acts_as" in who:  # The role of the user, and not the role of the app.
        who["role"] = who.pop("acts_as")
    real = packages.set_install_roles
    packages.set_install_roles = packages.check_install_roles
    try:
        return await ir._route(w, "PUT", pid or w.pid, email=email, org=org, grants=grants,
                               body=body, **who)
    finally:
        packages.set_install_roles = real


async def _ask(w: Any, *people: Any, act: str = "give", role: str = "rep",
               scope: str = "private", **who: Any) -> tuple[int, Any]:
    return await _call(w, {"scope": scope, "act": act, "role": role, "people": list(people)}, **who)


async def _card(w: Any, *people: Any, **kw: Any) -> dict[str, Any]:
    status, got = await _ask(w, *people, **kw)
    assert status == 200, got
    return got


async def _save(w: Any, card: dict[str, Any]) -> tuple[int, Any]:
    """The save as the chat tool sends it: from the card alone."""
    return await _put(w, w.pid, card["role_map"], card["scope"], based_on=card["map_hash"])


def _join(w: Any, team: str, *people: str) -> None:
    _admin(w, "INSERT INTO org_group_member (group_id, user_id, organization_id) SELECT g.id, u.id, "
              "g.organization_id FROM org_group g, app_user u WHERE g.organization_id = "
              "u.organization_id AND g.slug = :s AND u.email = ANY(:e)",
           s=team.removeprefix("group:"), e=list(people))


def _seed(w: Any, role_map: Any) -> None:
    _admin(w, "UPDATE package_install SET role_map = CAST(:m AS jsonb) WHERE app_id = "
              "CAST(:p AS uuid)", m=json.dumps(role_map))


# ── The whole answer, and the save that follows it ─────────────────────────


def test_r8_the_answer_of_one_give(rworld) -> None:
    w = rworld

    async def go() -> Any:
        await aud._share(w, ANA)
        assert (await _put(w, w.pid, {EDITOR: ["org"]}))[0] == 200
        return await _get(w, w.pid), await _card(w, "ana")

    before, got = _run(w, go)
    people = len(ir._members(w, "org"))
    assert len(got.pop("roles_hash")) == 64
    row = {"subject": ANA_LOW, "kind": "person", "name": "Ana Diaz"}
    reach = {"name": "Ana Diaz", "opens": True, "reason": None, "studio": True}
    assert got == {
        "package_id": w.pid, "act": "give", "role": "rep", "scope": "private", "scope_name": None,
        "version": 1, "roles": ["rep", "lead", EDITOR], "paused": False, "app_name": "Site visits",
        "map_hash": before["map_hash"], "dropped": [], "changes": True,
        "role_map": {EDITOR: ["org"], "rep": [ANA_LOW]},
        "asked": [{"position": 1, "result": "one", "subjects": [row], "subjects_more": 0,
                   "message": None}],
        "people": [{**row, "changes": True, "guest": False, "in_scope": True, "core": False,
                    "roles": [EDITOR, "rep"], "roles_wide": [EDITOR], "reach": reach}],
        "reveals": {}, "reads_apps": False, "core": False, "changed": [],
        "can": {
            "rep": {"visit": {"verbs": ["list", "create", "delete"], "closed": ["cost"],
                              "unread": ["cost"], "no_new": [], "changed": None, "where": "who"},
                    "note": {"verbs": ["list"], "closed": [], "unread": [], "no_new": [],
                             "changed": None, "where": None}},
            "lead": before["can"]["lead"], EDITOR: before["can"][EDITOR]},
        "reach": {ANA_LOW: reach, "org": {"name": None, "opens": True, "reason": None, "gets": 1,
                                          "people": people}},
    }


def test_r8_the_facts_of_a_check_are_the_facts_of_the_save(rworld) -> None:
    """A person, a team and everyone, given and taken, on the private install and on the
    one of a team. The answer of the PUT is the measure of each fact."""
    w = rworld
    _join(w, ENG, CAT, DEB)
    _admin(w, "UPDATE app_user SET status = 'suspended' WHERE email = :e", e=SUE)
    turns = [("give", "rep", [ANA, SALES]), ("give", "lead", ["everyone", "cat", "Engineers"]),
             ("give", "rep", [CAT, "org"]), ("take", "rep", [ANA, "Everyone in the company"]),
             ("take", "lead", ["engineers"]), ("take", "rep", [SALES, CAT]),
             ("give", EDITOR, [GUS, DEB, BEN]), ("take", "lead", ["cat", "org"])]

    async def go() -> None:
        await aud._share(w, ANA, GUS)
        await aud._install(w, SALES)
        for scope in ("private", SALES):
            assert (await _put(w, w.pid, {"rep": [SUE]}, scope))[0] == 200
            for act, role, people in turns:
                card = await _card(w, *people, act=act, role=role, scope=scope)
                assert card["roles_hash"] and card["changes"], card
                status, saved = await _save(w, card)
                assert status == 200, saved
                for key in (*role_facts.KEYS, "role_map", "version", "roles", "scope"):
                    assert card[key] == saved[key], (scope, act, role, key)
                # The row of a subject is the row of the list. A taken one is not there.
                for p in card["people"]:
                    assert p["subject"] not in saved["reach"] or (
                        saved["reach"][p["subject"]] == p["reach"])
            # Sue stays in the map: no turn named her.
            assert card["role_map"]["rep"] == [SUE] and saved["reach"][SUE]["reason"] == "not_active"

    _run(w, go)


def test_r8_the_roles_that_stay_and_the_facts_of_a_person(rworld) -> None:
    w = rworld
    _join(w, ENG, ANA)

    async def go() -> Any:
        assert (await _put(w, w.pid, {"rep": [ANA, ENG], "lead": ["org", SALES]}))[0] == 200
        await aud._share(w, CAT)
        give = await _card(w, CAT, BEN, GUS, ANA, SALES, "org")
        take = await _card(w, ANA, act="take")
        none = await _card(w, CAT, act="give", role="lead")
        already = await _card(w, ANA, role="rep")
        return give, take, none, already

    give, take, more, already = _run(w, go)
    rows = {p["subject"]: p for p in give["people"]}
    assert [(rows[s]["kind"], rows[s]["in_scope"], rows[s]["guest"]) for s in (CAT, BEN, SALES, "org")] == [
        ("person", True, False), ("person", False, False), ("team", None, None), ("everyone", None, None)]
    # Everyone has both roles now, so each role comes from a wide subject too.
    assert all(p["roles"] == ["lead", "rep"] for p in give["people"]), rows
    assert rows[BEN]["reach"]["reason"] == "no_share" and rows[GUS]["reach"]["studio"] is False
    assert rows["org"]["roles_wide"] == [] and rows[SALES]["roles_wide"] == ["lead", "rep"]
    assert rows["org"]["reach"]["gets"] == 1 and rows[ANA_LOW]["changes"] is False
    # Ana keeps rep through Engineers, and lead through everyone.
    [ana] = take["people"]
    assert ana["changes"] and ana["roles"] == ana["roles_wide"] == ["lead", "rep"]
    assert take["role_map"] == {"lead": sorted([SALES, "org"]), "rep": [ENG]}
    assert ANA_LOW not in take["reach"] and ana["reach"]["reason"] == "no_share"
    # Only the lead reveals the cost. The site is in the grant, and it is not sensitive.
    assert more["reveals"] == {"visit": ["cost"]} and take["reveals"] == {}
    assert already["changes"] is False and already["roles_hash"]
    assert already["role_map"] == {"lead": sorted([SALES, "org"]), "rep": sorted([ANA_LOW, ENG])}


def test_r8_a_guest_and_a_paused_app_say_so(rworld) -> None:
    from tests.unit.test_studio_share_check_r8 import _make_guests

    w = rworld
    _make_guests(w, GUS)
    _admin(w, "UPDATE apps SET paused_at = now() WHERE id = CAST(:p AS uuid)")

    async def go() -> Any:
        await aud._share(w, GUS)
        return await _card(w, GUS, CAT)

    got = _run(w, go)
    assert got["paused"] is True
    # The pause hides the reason, so the row says who has a share.
    assert [(p["guest"], p["in_scope"], p["reach"]["reason"]) for p in got["people"]] == [
        (True, True, "app_paused"), (False, False, "app_paused")]


# ── The match ──────────────────────────────────────────────────────────────


def test_r8_two_subjects_of_one_name_give_choices(rworld) -> None:
    w = rworld
    _admin(w, "UPDATE app_user SET display_name = 'Ana Sales' WHERE email = :e", e=CAT)

    async def go() -> list[Any]:
        return [await _card(w, *asked) for asked in (("ana",), ("SALES",), (BEN, "ana"), ("ána sales",))]

    two, mixed, late, exact = _run(w, go)
    [row] = two["asked"]
    assert row["result"] == "many" and [s["subject"] for s in row["subjects"]] == [ANA_LOW, CAT]
    # A name can fit a person and a team.
    assert [(s["kind"], s["name"]) for s in mixed["asked"][0]["subjects"]] == [
        ("person", "Ana Sales"), ("team", "Sales")]
    for got in (two, mixed, late):
        assert got["people"] == [] and got["changes"] is False
        for key in ("role_map", "roles_hash", "app_name", "reveals", "reads_apps", *role_facts.KEYS):
            assert got[key] is None, key
    assert [p["subject"] for p in exact["people"]] == [CAT] and exact["roles_hash"]


def test_r8_everyone_and_a_team_are_named_by_their_words(rworld) -> None:
    w = rworld
    _admin(w, "UPDATE org_group SET display_name = '' WHERE slug = :s", s=ENG.removeprefix("group:"))

    async def go() -> list[Any]:
        return [(await _card(w, one))["asked"][0] for one in (
            "everyone", "Everyone in the company", "org", "the company", "company", "in", "Everyone",
            SALES.upper().replace("GROUP", "group"), ENG.removeprefix("group:"), "group:none", "%", "_")]

    got = _run(w, go)
    assert [r["subjects"][0]["subject"] if r["subjects"] else None for r in got] == [
        "org", "org", "org", None, None, None, "org", SALES, ENG, None, None, None]


def test_r8_a_name_of_many_people_is_cut_and_counted(rworld) -> None:
    w = rworld
    _admin(w, "INSERT INTO app_user (email, display_name, role, status, organization_id) "
              "SELECT 'x' || n || :t, 'Xavier ' || n, 'employee', 'active', :o "
              "FROM generate_series(1, 3000) n", t=f".{TAG}@s3a1.test", o=w.a)
    got = _run(w, lambda: _card(w, *["xavier"] * share_check.MAX_ASKED))
    assert [len(a["subjects"]) for a in got["asked"]] == [share_check.MAX_MATCHES] * 10
    assert got["asked"][0]["subjects_more"] == 3000 - share_check.MAX_MATCHES


@asynccontextmanager
async def _seen() -> Any:
    """The text of each statement that the sessions of the route run."""
    seen: list[str] = []
    real = packages._tenant_session

    @asynccontextmanager
    async def session() -> Any:
        async with real() as db:
            run = db.execute

            async def execute(sql: Any, *a: Any, **k: Any) -> Any:
                seen.append(str(sql))
                return await run(sql, *a, **k)

            db.execute = execute
            yield db

    packages._tenant_session = session
    try:
        yield seen
    finally:
        packages._tenant_session = real


def _ran(w: Any, act: str, asked: tuple[str, ...]) -> tuple[list[bytes], list[list[str]]]:
    """The bytes of the answer for each of *asked*, and the statements it ran."""
    texts: list[list[str]] = []

    async def go() -> list[bytes]:
        out = []
        for one in asked:
            async with _seen() as seen:
                out.append(json.dumps(await _ask(w, one, act=act)).encode())
            texts.append(seen)
        return out

    return _run(w, go), texts


@pytest.mark.parametrize("bypass", [False, True])
def test_r8_nobody_has_one_answer(rworld, bypass: bool) -> None:
    """With *bypass*, the engine is the superuser, so only the org in each statement
    keeps org B out. The team of org B has a slug that org A does not have."""
    w = rworld
    for email, status in ((SUE, "suspended"), (ROB, "removed"), (DEB, "invited")):
        _admin(w, "UPDATE app_user SET status = :s WHERE email = :e", s=status, e=email)
    _admin(w, "INSERT INTO org_group (organization_id, slug, display_name) VALUES "
              "(CAST(:o AS uuid), :s, 'Zebra')", o=w.b, s=f"zebra{TAG}")
    if bypass:
        w.p = SimpleNamespace(admin_engine=w.p.admin_engine, app_url=w.p.admin_engine.url)
    who = (UNKNOWN, ZED, SUE, ROB, DEB, f"group:zebra{TAG}", "group:nobody")
    names = ("Nobody Here", "Zed Other", "Sue Spender", "Rob Gone", "Zebra")
    for act, message, more in (("give", role_check.NOBODY, ()),
                               # A take says the same of a member with no role.
                               ("take", role_check.NO_ROLE_HERE, (ANA, SALES, "org"))):
        exact, ran = _ran(w, act, (*who, *more))
        assert len(set(exact)) == 1, exact
        assert all(one == ran[0] for one in ran) and len(ran[0]) > 3
        by_name, ran = _ran(w, act, names)
        assert set(by_name) == set(exact) and all(one == ran[0] for one in ran)
        status, got = json.loads(exact[0])
        assert status == 200 and got["asked"] == [
            {"position": 1, "result": "none", "subjects": [], "subjects_more": 0, "message": message}]
        assert got["roles_hash"] is None and got["people"] == []


def test_r8_a_take_finds_a_suspended_person_by_address_only(rworld) -> None:
    w = rworld

    async def go() -> Any:
        assert (await _put(w, w.pid, {"rep": [SUE, ANA], "lead": [SUE]}))[0] == 200
        _admin(w, "UPDATE app_user SET status = 'suspended' WHERE email = :e", e=SUE)
        return await _card(w, "sue", act="take"), await _card(w, SUE, act="take"), await _card(
            w, ANA, act="take", role="lead")

    by_name, got, other = _run(w, go)
    assert by_name["asked"][0]["result"] == "none"
    [sue] = got["people"]
    assert got["role_map"] == {"rep": [ANA_LOW], "lead": [SUE]} and sue["roles"] == ["lead"]
    assert sue["reach"]["reason"] == "not_active" and sue["in_scope"] is None
    # Ana has a role in the list, and it is another one. So nothing changes.
    assert other["changes"] is False and other["people"][0]["roles"] == ["rep"]


# ── The new map and the refusals ───────────────────────────────────────────


def test_r8_a_role_that_the_version_lost_leaves_the_map(rworld) -> None:
    w = rworld
    _seed(w, {"ghost": [ANA_LOW, BEN], "rep": [CAT]})

    async def go() -> Any:
        assert (await _put(w, w.pid, {"ghost": [ANA], "rep": [CAT]}))[1]["code"] == "unknown_role"
        give, take = await _card(w, ANA), await _card(w, CAT, act="take")
        gone = await _ask(w, ANA, act="take", role="ghost")
        return give, take, gone, await _save(w, give)

    give, take, gone, saved = _run(w, go)
    assert give["dropped"] == take["dropped"] == [{"role": "ghost", "count": 2}]
    assert give["role_map"] == {"rep": sorted([ANA_LOW, CAT])} and take["role_map"] == {}
    assert saved[0] == 200 and _stored(w, w.pid) == {"private": give["role_map"]}
    assert gone[0] == 422 and gone[1]["code"] == "unknown_role" and "ghost" not in str(gone)


def test_r8_the_refusals_of_an_entry_name_its_place_and_never_the_entry(rworld) -> None:
    w = rworld
    cases: list[tuple[list[Any], str, int | None]] = [
        ([ANA, OWEN], "own_address", 2), (["owen"], "own_address", 1), ([], "no_people", None),
        ([ANA] * 11, "too_many_people", None), ([ANA, 7], "bad_people", 2), ([""], "bad_people", 1),
        (["group:"], "bad_people", 1), (["x@"], "bad_people", 1), ([ANA, "agent:helper"], "bad_people", 2),
        (["y" * 400], "bad_people", 1)]

    async def go() -> list[Any]:
        return [await _ask(w, *people) for people, _c, _n in cases]

    for (people, code, position), (status, got) in zip(cases, _run(w, go), strict=True):
        assert status == 422 and got["code"] == code and got.get("position") == position, got
        said = json.dumps(got)
        assert not any(str(p) in said for p in people if p and p != 7), got


def test_r8_the_check_refuses_what_the_save_refuses(rworld) -> None:
    """The same map through both functions of the store. The 201st subject and the group
    install with no group come from the route too."""
    w = rworld
    maps: list[Any] = [{"ghost": [ANA]}, {"rep": [ZED]}, {"rep": ["group:none"]}, {"rep": "x"}, 7,
                       {f"r{n}": [ANA] for n in range(21)}, {"rep": [f"p{n}@x.test" for n in range(201)]},
                       {"rep": [ANA, "nobody"]}]

    async def one(fn: Callable[..., Any], role_map: Any, based_on: str) -> Any:
        try:
            async with tenant_session(w.a) as db:
                iid = await store.private_install_id(db, app_id=w.pid, member=OWEN)
                return await fn(db, install_id=iid, role_map=role_map, based_on=based_on)
        except store.InstallError as exc:
            return exc.status, exc.detail_for(OWEN)

    async def go() -> Any:
        now = (await _get(w, w.pid))["map_hash"]
        pairs = [(await one(store.checked_role_map, m, h), await one(store.set_role_map, m, h))
                 for h in (now, "0" * 64) for m in maps]
        assert _stored(w, w.pid) == {"private": None}
        _admin(w, "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                  "SELECT 'q' || n || :t, 'Q ' || n, 'employee', 'active', :o "
                  "FROM generate_series(1, 200) n", t=f".{TAG}@s3a1.test", o=w.a)
        assert (await _put(w, w.pid, {"rep": [f"q{n}.{TAG}@s3a1.test" for n in range(1, 201)]}))[0] == 200
        full = await _ask(w, ANA)
        await aud._install(w, ENG)
        _admin(w, "DELETE FROM org_group WHERE slug = :s", s=ENG.removeprefix("group:"))
        lost = await _ask(w, ANA, scope=ENG)
        _admin(w, "UPDATE package_install SET version = NULL WHERE app_id = CAST(:p AS uuid) "
                  "AND scope_kind = 'private'")
        return pairs, full, lost, await _ask(w, ANA)

    pairs, full, lost, draft = _run(w, go)
    assert all(check == save and check[0] in (409, 422) for check, save in pairs), pairs
    assert {save[1]["code"] for _c, save in pairs} == {
        "unknown_role", "not_a_member", "unknown_group", "bad_role_map", "roles_changed"}
    assert full[0] == 422 and "200 subjects" in full[1]["message"]
    assert lost[0] == 422 and lost[1]["code"] == "unknown_group"
    assert draft[0] == 422 and draft[1]["code"] == "no_version"


def test_r8_a_bad_body_is_422_and_a_scope_with_no_install_is_404(rworld) -> None:
    w = rworld
    good = {"scope": "private", "act": "give", "role": "rep", "people": [ANA]}

    async def go() -> list[Any]:
        return [await _call(w, {**good, **bad}) for bad in (
            {"act": None}, {"act": "GIVE"}, {"act": ["give"]}, {"role": None}, {"role": ""}, {"role": 7},
            {"people": ANA}, {"people": None}, {"scope": ANA}, {"scope": None}, {"scope": SALES},
            {"role": f"ana {ANA}"})]

    got = _run(w, go)
    assert [s for s, _ in got] == [422] * 10 + [404, 422], got
    assert "@" not in json.dumps(got)


# ── What moves the hash ────────────────────────────────────────────────────


def _moves() -> dict[str, tuple[dict[str, Any], str]]:
    """The check and the change after it, by name. Each one moves a fact of the card."""
    user = "UPDATE app_user SET {} WHERE email = '" + ANA + "'"
    app = "UPDATE apps SET {} WHERE id = CAST(:p AS uuid)"
    inst = "UPDATE package_install SET {} WHERE app_id = CAST(:p AS uuid)"
    ana, team, wide = {"people": [ANA]}, {"people": [SALES]}, {"people": ["org"]}
    join = ("INSERT INTO org_group_member (group_id, user_id, organization_id) SELECT g.id, u.id, "
            "g.organization_id FROM org_group g, app_user u WHERE g.organization_id = "
            "u.organization_id AND g.slug = '{}' AND u.email = '{}'")
    sales, eng = SALES.removeprefix("group:"), ENG.removeprefix("group:")
    return {
        "the name of the person": (ana, user.format("display_name = 'Ana Other'")),
        "a suspension": (ana, user.format("status = 'suspended'")),
        "a removal": (ana, user.format("status = 'removed'")),
        "the share": (ana, "DELETE FROM app_grants WHERE app_id = CAST(:p AS uuid)"),
        "the right to AI Studio": (ana, "INSERT INTO user_permission_override (user_id, permission, "
                                   "effect, organization_id) SELECT id, 'feature:studio', 'deny', "
                                   "organization_id FROM app_user WHERE email = '" + ANA + "'"),
        "a role through a team": (ana, join.format(eng, ANA)),
        "the pause of the app": (ana, app.format("paused_at = now()")),
        "the pause of the install": (ana, inst.format("state = 'paused'")),
        "the end of the install": (ana, inst.format("ends_at = now() - interval '1 minute'")),
        "the map": (ana, inst.format("role_map = '{\"lead\": [\"org\"]}'")),
        "an old role in the map": (ana, inst.format(
            f"role_map = '{{\"lead\": [\"{ENG}\"], \"ghost\": [\"org\"]}}'")),
        "a newer version of the roles": (ana, "UPDATE studio_objects SET access = "
                                         "'[{\"role\": \"rep\", \"read\": \"all\"}]' WHERE "
                                         "package_id = CAST(:p AS uuid) AND name = 'visit'"),
        "the name of the team": (team, "UPDATE org_group SET display_name = 'Sellers' WHERE slug = '"
                                 + sales + "'"),
        "a member of the team": (team, join.format(sales, CAT)),
        "a delete of the team": (team, f"DELETE FROM org_group WHERE slug = '{sales}'"),
        "a share of the company": (wide, "INSERT INTO app_grants (organization_id, app_id, subject, role, "
                                   "granted_by) SELECT organization_id, app_id, '" + CAT + "', role, granted_by "
                                   "FROM app_grants WHERE app_id = CAST(:p AS uuid)"),
        # The grant names the site too. A higher level makes it a field that the role reveals.
        "a higher level of a field": ({**ana, "role": "lead"},
                                      "UPDATE studio_object_fields SET spec = spec || "
                                      "'{\"sensitivity\": \"personal\"}' WHERE key = 'site' AND object_id IN "
                                      "(SELECT id FROM studio_objects WHERE package_id = CAST(:p AS uuid))"),
    }


@pytest.mark.parametrize("name", _moves())
def test_r8_each_fact_of_the_card_moves_the_hash(rworld, name: str) -> None:
    w = rworld
    body, sql = _moves()[name]
    body = {"scope": "private", "act": "give", "role": "rep", **body}

    async def go() -> list[Any]:
        await aud._share(w, ANA)
        assert (await _put(w, w.pid, {"lead": [ENG]}))[0] == 200
        first, same = await _call(w, body), await _call(w, body)
        _admin(w, sql)
        return [got[1]["roles_hash"] for got in (first, same, await _call(w, body))]

    first, same, moved = _run(w, go)
    assert first and first == same and moved != first


def test_r8_the_hash_holds_each_part_that_the_docstring_names(rworld, monkeypatch) -> None:
    """One fact often moves two parts, so the moves above cannot tell a part that is gone.
    This test names each part, with the value of the answer."""
    w, real, seen = rworld, role_check._hash, []

    def spy(shown: Any) -> str:
        seen.append(json.loads(json.dumps(shown)))
        return real(shown)

    monkeypatch.setattr(role_check, "_hash", spy)

    async def go() -> Any:
        await aud._install(w, SALES)
        _admin(w, "UPDATE package_install SET role_map = CAST(:m AS jsonb) WHERE app_id = "
                  "CAST(:p AS uuid)", m=json.dumps({"ghost": [CAT]}))
        return await _card(w, ANA, SALES, role="lead", scope=SALES)

    got = _run(w, go)
    assert got["reveals"] and got["dropped"] and got["scope_name"] == "Sales"
    assert seen == [{**{k: got[k] for k in (
        "package_id", "act", "role", "scope", "scope_name", "version", "paused", "map_hash", "dropped",
        "app_name", "reveals", "reads_apps", "people", "core", "changed")}, "can": got["can"]["lead"]}]


def test_r8_the_act_the_role_the_scope_and_the_order(rworld) -> None:
    """Each check has a hash of its own. The order of the entries is no part of it, and
    neither is a fact of a person whom the card does not name."""
    w = rworld

    async def go() -> Any:
        await aud._install(w, SALES)
        for scope in ("private", SALES):
            assert (await _put(w, w.pid, {"rep": [ANA, CAT], "lead": [GUS]}, scope))[0] == 200
        kinds = [await _card(w, ANA, CAT, **kw) for kw in (
            {}, {"role": "lead"}, {"act": "take"}, {"scope": SALES})]
        one, turned = await _card(w, ANA), await _card(w, CAT, ANA)
        _admin(w, "UPDATE app_user SET display_name = 'Gustav' WHERE email = :e", e=GUS)
        return kinds, one, turned, await _card(w, ANA)

    kinds, one, turned, after = _run(w, go)
    assert len({k["roles_hash"] for k in (*kinds, one)}) == 5
    assert turned["roles_hash"] == kinds[0]["roles_hash"]
    assert after["reach"][GUS]["name"] == "Gustav" and after["roles_hash"] == one["roles_hash"]
    assert kinds[3]["scope_name"] == "Sales" and kinds[3]["people"][0]["in_scope"] is False


@pytest.mark.parametrize("move", ["unshare", "removal", "save"])
def test_r8_a_save_from_an_old_card_writes_nothing(rworld, move: str) -> None:
    w = rworld

    async def go() -> Any:
        await aud._share(w, ANA)
        assert (await _put(w, w.pid, {"rep": [ANA]}))[0] == 200
        card = await _card(w, CAT, act="give")
        if move == "unshare":
            async with tenant_session(w.a) as db:
                iid = await store.private_install_id(db, app_id=w.pid, member=OWEN)
                await store.clear_role_subject(db, ANA, install_id=iid)
        elif move == "removal":
            async with tenant_session(w.a) as db:
                await store.end_removed_member(db, member=ANA)
        else:
            assert (await _put(w, w.pid, {"rep": [ANA, BEN]}))[0] == 200
        now = _stored(w, w.pid)
        return now, await _save(w, card), await _card(w, CAT), card

    now, (status, got), again, card = _run(w, go)
    assert status == 409 and got["code"] == "roles_changed" and _stored(w, w.pid) == now
    assert again["roles_hash"] != card["roles_hash"]


def test_r8_a_save_reads_the_map_under_its_two_locks(rworld) -> None:
    """A finding of the verifier of 1c-3a. The save compares ``based_on`` with a map that it
    read after the org lock and with the row lock, so no other save can come between. Mutation:
    read with ``_ROLE_MAP_SQL``, or read before ``_lock_org``."""
    w = rworld
    seen: list[str] = []

    async def go() -> None:
        async with tenant_session(w.a) as db:
            iid = await store.private_install_id(db, app_id=w.pid, member=OWEN)
            run = db.execute

            async def execute(sql: Any, *a: Any, **k: Any) -> Any:
                seen.append(str(sql))
                return await run(sql, *a, **k)

            db.execute = execute
            await store.set_role_map(db, install_id=iid, role_map={"rep": [ANA]})

    _run(w, go)
    lock, save = seen.index(store._LOCK_SQL), seen.index(store._SET_ROLE_MAP_SQL)
    reads = [n for n, sql in enumerate(seen) if "package_install.role_map" in sql]
    assert lock < reads[0] < save, seen
    assert seen[reads[0]] == store._ROLE_MAP_LOCK_SQL and store._ROLE_MAP_LOCK_SQL.endswith(
        "FOR UPDATE OF package_install")


# ── Who reads, and what leaves ─────────────────────────────────────────────


@pytest.mark.parametrize(("who", "want"), [
    ({"agent": AgentScope(connection_id=str(uuid.uuid4()))}, 404), ({"run_agent": "helper"}, 404),
    ({"sandbox": SandboxScope(run_id="r", thread_id="t", phase="run")}, 404),
    ({"acts_as": UserRole.AGENT}, 404), ({"grants": vr.STUDIO}, 403), ({"email": ANA}, 404),
    ({"email": ZED, "org": "b"}, 404), ({"email": OWEN, "org": "b"}, 404), ({"flag": "off"}, 404),
    ({"flag": "host"}, 404), ({"pid": "gone"}, 404)],
    ids=["agent", "run", "sandbox", "service", "no_verb", "not_the_owner", "org_b", "org_b_same_address",
         "flag_off", "host_off", "unknown_app"])
def test_r8_who_may_not_ask_gets_no_name(rworld, monkeypatch, who: dict[str, Any], want: int) -> None:
    w = rworld
    who = dict(who)
    if who.get("org") == "b":
        who["org"] = w.b
        # The flags hold org B too, so the owner check alone refuses.
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", f"{w.a},{w.b}")
    flag = who.pop("flag", None)
    if who.get("pid"):
        who["pid"] = str(uuid.uuid4())

    async def go() -> list[Any]:
        assert (await _put(w, w.pid, {"rep": [CAT]}))[0] == 200
        if flag:
            monkeypatch.setattr(get_settings(), "studio_app_roles_orgs" if flag == "off"
                                else "package_host_orgs", w.b)
        return [await _ask(w, "cat", act=act, **who) for act in ("give", "take")]

    got = _run(w, go)
    assert [s for s, _ in got] == [want, want] and "Cat" not in json.dumps(got), got
    if want == 404:
        assert got == [(404, "Not found")] * 2


def _rows(w: Any) -> dict[str, Any]:
    """Each row of :data:`TABLES`, with the transaction that wrote it."""
    with w.p.admin_engine.connect() as c:
        return {t: c.execute(text(f"SELECT CAST(ctid AS text), CAST(xmin AS text), CAST(xmax AS text) "
                                  f"FROM {t} ORDER BY 1")).all() for t in TABLES}


def test_r8_the_check_takes_no_lock_writes_nothing_and_logs_no_person(rworld, monkeypatch) -> None:
    """Another session holds the row of the app, the install and the org lock. The check
    answers in a transaction that refuses each write and each row lock."""
    w = rworld
    real = packages._tenant_session

    @asynccontextmanager
    async def read_only() -> Any:
        async with real() as db:
            await db.execute(text("SET TRANSACTION READ ONLY"))
            await db.execute(text("SET LOCAL lock_timeout = '2s'"))
            yield db

    async def go() -> list[Any]:
        assert (await _put(w, w.pid, {"rep": [ANA, SALES, "org"]}))[0] == 200
        async with tenant_session(w.a) as db:
            await db.execute(text("SELECT 1 FROM apps WHERE id = CAST(:p AS uuid) FOR UPDATE"), {"p": w.pid})
            iid = await store.private_install_id(db, app_id=w.pid, member=OWEN)
            await store.locked_install(db, iid, "a test")
            assert await asyncio.to_thread(ir._busy, w)
            monkeypatch.setattr(packages, "_tenant_session", read_only)
            before = _rows(w)
            with structlog.testing.capture_logs() as logs:
                got = [await asyncio.wait_for(_ask(w, *people, act=act, role=role), 10)
                       for act in ("give", "take") for role in ("rep", "ghost")
                       for people in ((ANA, SALES, "org"), ("sal",), (OWEN,))]
            assert _rows(w) == before
        return [got, logs]

    got, logs = _run(w, go)
    assert [s for s, _ in got] == [200, 200, 422, 422, 422, 422] * 2
    assert got[0][1]["roles_hash"] and got[6][1]["roles_hash"]
    said = json.dumps(logs, default=str)
    assert "@" not in said and "Ana" not in said and "Sales" not in said and SALES not in said
    assert len(_audits(w, w.pid)) == 1  # the save alone


def test_r8_200_subjects_in_an_org_of_5000_people(rworld) -> None:
    """The statements of a check are the same for a map of four subjects in a small org and
    for a full map in a large one."""
    w = rworld
    people = [f"p{n}.{TAG}@s3a1.test" for n in range(1, 151)]
    teams = [f"group:t{n}{TAG}" for n in range(1, 41)]

    async def ask(held: list[str], *asked: str) -> tuple[list[dict[str, Any]], list[list[str]]]:
        assert (await _put(w, w.pid, {"rep": held}))[0] == 200
        cards, ran = [], []
        for act, some in (("give", asked), ("take", (held[0], held[-1]))):
            async with _seen() as seen:
                cards.append(await _card(w, *some, act=act))
            ran.append(seen)
        return cards, ran

    _cards, few = _run(w, lambda: ask([SALES, ENG, ANA, BEN], CAT, "org"))
    aud._many(w, 5000, 40)
    (give, take), many = _run(w, lambda: ask(
        [*teams, *people], *(f"p{n}.{TAG}@s3a1.test" for n in range(200, 209)), "org"))
    assert len(give["reach"]) == 200 and len(give["people"]) == 10 and len(take["reach"]) == 188
    assert many == few and all(few), [len(x) for x in (*few, *many)]
