"""WS-STU SHARE-3a-3a — the check of a share, with no database (task 6701).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-3a-3.md``. Code:
``package_host/share_check.py`` and ``check_share``, ``share_package`` and
``unshare_package`` of ``routes/studio/packages.py``. The R8 twin is
``tests/unit/test_studio_share_check_r8.py``, and it holds the mutations.
"""

from __future__ import annotations

import ast
import asyncio
import inspect
import re
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_auth.access import MAX_MEMBERS_AT_ONCE
from acb_common import get_settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.package_host import promotion, share_check
from gateway.package_host import store as host_store
from gateway.routes.studio import actions, packages
from gateway.studio import objects_store, packages_store
from gateway.studio.objects_store import FieldSpec

from tests.unit import _r8_lists as r8_lists

OWEN = "owen@s3a3.test"
PID, INSTALL, ORG = (str(uuid.uuid4()) for _ in range(3))
HASH = "a" * 64
PUBLISHER = ("feature:studio", "studio:publish")
#: The three routes, with a body that the route accepts.
ROUTES = (
    ("POST", "share/check", {"people": ["Ana"]}),
    ("POST", "share", {"people": ["ana@s3a3.test"]}),
    ("DELETE", "share/ana@s3a3.test", None),
)


# ── The match of a name ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("typed", "name", "hit"),
    [
        ("ana", "Ana Diaz", True),
        ("DIAZ ana", "Ana Diaz", True),
        ("an", "Ana Diaz", False),
        ("Ana Moss", "Ana Diaz", False),
        ("jose", "José Müller", True),
        ("José", "Jose Muller", True),
        ("strasse", "Straße", True),
        ("O'Brien", "Sean O\u2019Brien", True),
        ("Jean", "Jean-Luc Picard", True),
        ("A\u200bna", "Ana Diaz", True),
        ("विजय", "विजय कुमार", True),
        ("सनील", "सुनील", False),  # a vowel sign is a part of the word
        ("%", "Ana Diaz", False),
        ("_", "Ana Diaz", False),
        ("An_", "Ana Diaz", False),
        ("%Ana%", "Ana Diaz", True),  # the sign only splits the words
    ],
)
def test_a_name_matches_by_whole_words(typed: str, name: str, hit: bool) -> None:
    ask = share_check.Ask(words=share_check.words(typed))
    folded = {"ana@s3a3.test": share_check.words(name)}
    got = share_check._matches(ask, {"ana@s3a3.test": name}, folded, OWEN)
    assert got == (["ana@s3a3.test"] if hit else [])


def test_the_owner_is_no_match_beside_another_person_and_a_refusal_alone() -> None:
    known = {OWEN: "Sam Owner", "sam@s3a3.test": "Sam Moss"}
    folded = {e: share_check.words(n) for e, n in known.items()}
    sam, owner = (share_check.Ask(words=share_check.words(w)) for w in ("sam", "owner"))
    assert share_check._matches(sam, known, folded, OWEN) == ["sam@s3a3.test"]
    with pytest.raises(promotion.ShareRefused) as exc:
        share_check._matches(owner, known, folded, OWEN)
    assert exc.value.code == "own_address"


@pytest.mark.parametrize(
    ("people", "code"),
    [
        ("Ana", "bad_people"),
        (None, "bad_people"),
        ([], "no_people"),
        ([7], "bad_people"),
        (["  "], "bad_people"),
        (["a\x00b"], "bad_people"),
        (["x" * 321], "bad_people"),
        (["Ana"] * 11, "too_many_people"),
        (["a b@s3a3.test"], "bad_people"),
        (["group:sales"], "not_a_person"),
        (["org"], "not_a_person"),
        (["agent:x"], "bad_people"),
        (["OWEN@s3a3.test"], "own_address"),
    ],
)
def test_a_bad_list_is_refused_and_no_text_repeats_it(people: Any, code: str) -> None:
    with pytest.raises(promotion.ShareRefused) as exc:
        share_check.asks(people, OWEN)
    assert exc.value.code == code and "s3a3" not in str(exc.value)
    # Only a refusal of one entry has a place. A refusal of the whole list has none.
    whole = not isinstance(people, list) or len(people) != 1
    assert exc.value.detail_for(OWEN).get("position") == (None if whole else 1)


@pytest.mark.parametrize("bad", ["a b@s3a3.test", "group:sales", OWEN, 7, "x" * 321])
def test_a_refusal_names_the_position_of_the_entry_and_not_its_text(bad: Any) -> None:
    with pytest.raises(promotion.ShareRefused) as exc:
        share_check.asks(["Ana", "ben@s3a3.test", bad, "Cat"], OWEN)
    got = exc.value.detail_for(OWEN)
    assert got["position"] == 3 and str(bad) not in str(got)
    # The share itself answers as before, with no new key.
    with pytest.raises(promotion.ShareRefused) as exc:
        share_check.addresses(["ben@s3a3.test", bad], OWEN)
    assert set(exc.value.detail_for(OWEN)) == {"code", "message"}


def test_the_caps_stay_inside_one_read_of_the_right() -> None:
    assert share_check.MAX_ASKED * share_check.MAX_MATCHES <= MAX_MEMBERS_AT_ONCE
    assert promotion.MAX_PEOPLE <= MAX_MEMBERS_AT_ONCE


# ── The hash ───────────────────────────────────────────────────────────────


def _shown() -> dict[str, Any]:
    return {
        "package_id": PID, "act": "share", "app_name": "Visits", "version": 1,
        "installed_version": 1, "kept": True, "ends_at": None, "paused": False,
        "people": [
            {"email": e, "name": e[0], "has_studio": True, "guest": False} for e in ("b@x", "a@x")
        ],
    }


def test_the_hash_covers_each_fact_and_not_the_order_of_the_people() -> None:
    base = share_check._hash(_shown())
    assert re.fullmatch(r"[0-9a-f]{64}", base)
    turned = _shown()
    turned["people"].reverse()
    assert share_check._hash(turned) == base
    for key in _shown():
        moved = _shown()
        moved[key] = moved[key][:1] if key == "people" else "other"
        assert share_check._hash(moved) != base, key
    for key in _shown()["people"][0]:
        moved = _shown()
        moved["people"][0][key] = "other"
        assert share_check._hash(moved) != base, key


# ── The routes ─────────────────────────────────────────────────────────────


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    w = SimpleNamespace(calls=[], sessions=0, card={"share_hash": HASH}, install=INSTALL)

    @asynccontextmanager
    async def session() -> Any:
        w.sessions += 1
        yield object()

    def read(name: str) -> Any:
        async def target(db: Any, member: str, pid: str) -> Any:
            w.calls.append(name)
            if member != OWEN or pid != PID:
                return None
            return packages_store.InstallTarget(package_id=pid, live_version=1)
        return target

    async def find(db: Any, *, app_id: str, member: str) -> str | None:
        return w.install

    async def card(db: Any, **kw: Any) -> dict[str, Any]:
        w.calls.append("card")
        w.card_args = kw
        return w.card

    async def share(db: Any, *, install_id: str, emails: Any, sharer: str) -> tuple[str, ...]:
        w.calls.append("share")
        return tuple(emails)

    async def unshare(db: Any, **kw: Any) -> bool:
        w.calls.append("unshare")
        return True

    async def audit(db: Any, **kw: Any) -> None:
        w.calls.append("audit")

    monkeypatch.setattr(packages, "_tenant_session", session)
    monkeypatch.setattr(packages, "record_app_audit_in", audit)
    monkeypatch.setattr(packages_store, "lock_for_install", read("lock"))
    monkeypatch.setattr(packages_store, "read_install_target", read("read"))
    monkeypatch.setattr(host_store, "private_install_id", find)
    monkeypatch.setattr(share_check, "card", card)
    monkeypatch.setattr(promotion, "share_with_people", share)
    monkeypatch.setattr(promotion, "unshare_person", unshare)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
    return w


def _send(method: str, path: str, body: Any, pid: str = PID, **who: Any) -> tuple[int, Any]:
    grants = who.pop("grants", PUBLISHER)
    fields = {"email": OWEN, "role": UserRole.EMPLOYEE, "organization_id": ORG,
              "access": build_access(list(grants)), **who}
    app = FastAPI()
    app.include_router(actions.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(**fields)
    got = TestClient(app).request(method, f"/studio/packages/{pid}/{path}", json=body)
    return got.status_code, got.json().get("detail", got.json())


@pytest.mark.parametrize("route", ROUTES)
def test_a_person_passes_and_an_agent_a_run_and_a_sandbox_get_404(
    world: SimpleNamespace, route: tuple[str, str, Any]
) -> None:
    assert _send(*route)[0] == 200
    world.calls.clear()
    world.sessions = 0
    for who in ({"agent": SimpleNamespace(actor_via="mcp:x")}, {"sandbox": SimpleNamespace()},
                {"run_agent": "agent-x"}, {"role": UserRole.AGENT}):
        # The 404 comes before the 403, so an agent learns nothing of the right.
        for grants in (PUBLISHER, ("feature:studio",)):
            assert _send(*route, grants=grants, **who) == (404, "Not found"), who
    assert world.sessions == 0 and world.calls == []


def test_the_gates_of_the_check_are_the_gates_of_the_share(
    world: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    check, share = ROUTES[0], ROUTES[1]
    for case in ({"grants": ("feature:studio",)}, {"email": "ben@s3a3.test"}, {"pid": "x"}):
        got = _send(*check, **case)
        assert got == _send(*share, **case) and got[0] in (403, 404), case
    world.install = None
    got = _send(*check)
    assert got == _send(*share) and got[1]["code"] == "private_only"
    for off in ("studio_orgs", "package_host_orgs"):
        with monkeypatch.context() as m:
            m.setattr(get_settings(), off, "")
            assert _send(*check) == (404, "Not found")


def test_the_check_reads_with_no_lock_and_writes_no_audit_row(world: SimpleNamespace) -> None:
    status, got = _send("POST", "share/check", {"people": ["Ana"], "act": "unshare"})
    assert (status, got) == (200, world.card) and world.calls == ["read", "card"]
    assert world.card_args["locked"] is False and world.card_args["act"] == "unshare"
    assert world.card_args["owner"] == OWEN


@pytest.mark.parametrize("act", ["install", None, 1, ["share"], ""])
def test_a_bad_act_is_422(world: SimpleNamespace, act: Any) -> None:
    status, got = _send("POST", "share/check", {"people": ["Ana"], "act": act})
    assert status == 422 and got["errors"][0]["path"] == "$.act"


def test_a_share_with_no_key_builds_no_card(world: SimpleNamespace) -> None:
    assert _send("POST", "share", {"people": ["a@x.test"]}) == (200, {"people": ["a@x.test"]})
    assert world.calls == ["lock", "share", "audit"]


def test_a_share_with_the_keys_compares_the_card_under_the_locks(world: SimpleNamespace) -> None:
    body = {"people": ["a@x.test"], "version": 1, "share_hash": HASH}
    assert _send("POST", "share", body)[0] == 200
    assert world.calls == ["lock", "card", "share", "audit"]
    assert world.card_args["locked"] is True


@pytest.mark.parametrize(
    ("change", "card", "code"),
    [
        ({"version": 2}, HASH, "version_changed"),
        ({"share_hash": "b" * 64}, HASH, "consent_changed"),
        ({}, None, "consent_changed"),
    ],
)
def test_a_difference_is_409_and_nothing_is_written(
    world: SimpleNamespace, change: dict[str, Any], card: str | None, code: str
) -> None:
    world.card = {"share_hash": card}
    status, got = _send("POST", "share",
                        {"people": ["a@x.test"], "version": 1, "share_hash": HASH, **change})
    assert status == 409 and got["code"] == code
    assert "share" not in world.calls and "audit" not in world.calls


@pytest.mark.parametrize(
    "keys",
    [
        {"version": 1}, {"share_hash": HASH}, {"version": 1, "share_hash": None},
        {"version": None, "share_hash": None}, {"version": True, "share_hash": HASH},
        {"version": "1", "share_hash": HASH}, {"version": 1, "share_hash": "a" * 63},
        {"version": 1, "share_hash": HASH.upper()}, {"version": 0, "share_hash": HASH},
    ],
)
def test_one_key_alone_or_a_bad_key_is_422_and_never_a_share(
    world: SimpleNamespace, keys: dict[str, Any]
) -> None:
    status, _got = _send("POST", "share", {"people": ["a@x.test"], **keys})
    assert status == 422 and world.calls == ["lock"]


# ── The role ───────────────────────────────────────────────────────────────


_ED = "+editor"


@pytest.mark.parametrize("on, role, core, verbs, want", [
    (False, _ED, False, ["create"], {}),
    (True, "ghost", False, ["create"], ([], False, False, set(), False)),
    (True, _ED, False, ["create"], ([_ED], True, False, {_ED}, False)),
    (True, _ED, False, ["list", "update"], ([_ED], True, False, {_ED}, False)),
    (True, _ED, True, ["create", "delete"], ([_ED], False, False, {_ED}, True)),
    # SHARE-3a-2b: a person with no role reads it too, so the card does not ask for a role.
    (True, "ghost", True, ["create"], ([], False, False, set(), True)),
    (True, _ED, False, ["list", "get", "delete"], ([_ED], False, True, {_ED}, False)),
    (True, _ED, False, ["update", "delete"], ([_ED], True, True, {_ED}, False))])
def test_the_role_follows_the_flag_and_the_answer_of_the_app_read(
    monkeypatch: pytest.MonkeyPatch, on: bool, role: str, core: bool, verbs: list[str], want: Any,
) -> None:
    """With the flag off no statement runs. An app that reads CRM records or tasks
    saves nothing for a viewer (BRAIN-8a), and so does an app with no such action."""
    ran: list[str] = []

    class Db:
        async def execute(self, sql: Any, _params: Any = None) -> Any:
            ran.append(str(sql))
            found = [SimpleNamespace(
                id="i1", version=1, manifest={
                    "objects": [{"name": "deal", "fields": [{"key": "a", "type": "text"}]}],
                    "actions": [{"id": v, "uses": f"object:deal.{v}"} for v in verbs]},
                role_map={role: ["org"]})]
            return SimpleNamespace(all=lambda: found)

    async def core_app(_db: Any, _app: Any, member: str, rule: Any) -> bool:
        assert (member, rule) == ("ben@s3a3.test", "rule")
        return core

    async def copy_rule(_db: Any, _app: Any) -> str:
        return "rule"

    async def objects(_db: Any, _app: str) -> list[Any]:
        return [objects_store.StudioObject(  # type: ignore[arg-type]
            "o1", "app", "deal", None, OWEN, None, None, (FieldSpec(key="a", type="text"),))]

    monkeypatch.setattr(share_check, "list_objects", objects)
    monkeypatch.setattr(share_check.viewer, "core_app", core_app)
    monkeypatch.setattr(share_check.viewer, "copy_rule", copy_rule)
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", "*" if on else "")
    got = asyncio.run(share_check._roles(Db(), "app", "org-1", {"ben@s3a3.test": ("i1", None)}, {}))
    assert got == (want and {("ben@s3a3.test", "i1"): want})
    assert bool(ran) is on


# ── The source ─────────────────────────────────────────────────────────────


def test_each_statement_names_the_org_and_takes_no_lock_and_no_pattern() -> None:
    bound = f"organization_id = {host_store._BOUND_ORG}"
    assert share_check._MEMBERS_SQL.count(bound) == 1
    assert share_check._SHARED_SQL.count(bound) == 3
    assert share_check._GUESTS_SQL.count(bound) == 2
    assert share_check._INSTALLED_SQL.count(bound) == 1
    # The audience route runs its own text, and the card names its people in each part.
    whole, named = host_store._audience_sql(), host_store._audience_sql(True)
    assert ":only" not in whole and named.count("ANY(CAST(:only AS text[]))") == 3
    assert "FOR " not in named and named.count(bound) == whole.count(bound)
    groups = inspect.getsource(host_store.read_groups_of)
    assert "u.organization_id = {_BOUND_ORG}" in groups and "n.organization_id = {_BOUND_ORG}" in groups
    assert promotion.MET_ROWS_READ_SQL.count(bound) == 1
    assert host_store._MEMBER_ADDRESS_SQL.count(bound) == 1
    for sql in (share_check._MEMBERS_SQL, share_check._SHARED_SQL, share_check._GUESTS_SQL,
                share_check._INSTALLED_SQL, promotion.MET_ROWS_READ_SQL):
        assert not re.search(r"FOR (UPDATE|SHARE|KEY|NO)|LIKE|~|pg_advisory|INSERT|UPDATE", sql)


def test_no_log_line_names_a_person_and_the_check_sends_nothing() -> None:
    src = inspect.getsource(share_check)
    assert "_log" not in src and "logger" not in src and "notif" not in src
    tree = ast.parse(inspect.getsource(packages))
    for name in ("check_share", "_share_card", "share_package", "unshare_package"):
        fn = next(n for n in tree.body if getattr(n, "name", "") == name)
        keys = {k.arg for c in ast.walk(fn) if isinstance(c, ast.Call)
                and ast.unparse(c.func).startswith("_log.") for k in c.keywords}
        assert keys <= {"package_id", "count", "removed"}, name


def test_a_read_of_the_install_row_misses_as_the_lock_does() -> None:
    class _Db:
        async def execute(self, sql: Any, _params: Any) -> Any:
            assert "FOR UPDATE" not in str(sql)
            return SimpleNamespace(first=lambda: None)

    with pytest.raises(host_store.InstallNotFound):
        asyncio.run(host_store.read_install_row(_Db(), INSTALL))


def test_the_r8_twin_is_in_the_must_run_list() -> None:
    assert "tests/unit/test_studio_share_check_r8.py" in r8_lists.must_run()
